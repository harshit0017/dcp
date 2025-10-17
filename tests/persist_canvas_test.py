from pathlib import Path
from datetime import datetime
import json
import pytest

from src.tools.persist_canvas import persist_canvas_impl


@pytest.fixture
def sample_canvas() -> dict:
    return {
        "customer": {"name": "Sam", "company": "Acme Co"},
        "requirements": {
            "gpm": 75,
            "head_ft": 100,
            "fluid": "water",
            "power": "460V_3ph",
            "environment": "non-ATEX",
        },
        "configuration": {
            "family": "P100",
            "motor_hp": 5,
            "voltage": "460V_3ph",
            "seal_type": "Mechanical",
            "material": "CastIron",
            "mount": "CloseCoupled",
            "impeller": "IMP-120-M",
            "atex": False,
        },
        "rationale": "Chosen for 75 GPM @ 100 ft; close-coupled acceptable at 5 HP; mechanical seal for low maintenance.",
        "bom": [
            {"sku": "PUMP-CASING-P100-CastIron", "desc": "Pump casing P100 CI", "qty": 1, "unit_price": 700, "ext_price": 700},
            {"sku": "IMP-120-M", "desc": "Impeller 120 Medium", "qty": 1, "unit_price": 300, "ext_price": 300},
        ],
        "pricing": {"list_total": 1000.0, "discount_pct": 20.0, "discount_amount": 200.0, "net_total": 800.0},
        "open_questions": ["Confirm delivery timeline"],
        "next_steps": ["Confirm fluid compatibility"],
    }


def test_persist_canvas_creates_json_and_md(tmp_path: Path, sample_canvas: dict):
    now = datetime(2025, 1, 2, 3, 4, 5)
    out = persist_canvas_impl(sample_canvas, runs_dir=tmp_path, now=now)
    assert out.endswith("quote-20250102_030405.json")

    json_path = tmp_path / "quote-20250102_030405.json"
    md_path = tmp_path / "quote-20250102_030405.md"

    assert json_path.exists()
    assert md_path.exists()

    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["customer"]["company"] == "Acme Co"
    assert data["configuration"]["motor_hp"] == 5
    assert len(data["bom"]) == 2

    md = md_path.read_text(encoding="utf-8")
    assert "# Quote for Acme Co" in md
    assert "**Contact:** Sam" in md
    assert "## Requirements" in md

    # Updated: check BOM table structure rather than exact old header
    assert "| SKU" in md
    assert "Description" in md
    assert "Qty" in md
    assert "Unit Price" in md
    assert "Ext Price" in md
    assert md.count("|") > 5

    assert "- **Net Total:** $800.00" in md



def test_persist_canvas_escapes_pipes_in_descriptions(tmp_path: Path, sample_canvas: dict):
    sample_canvas = dict(sample_canvas)
    sample_canvas["bom"] = [
        {
            "sku": "CPL-STD",
            "desc": "Flexible coupling A|B variant",  # contains pipe
            "qty": 1,
            "unit_price": 90.0,
            "ext_price": 90.0,
        }
    ]
    out = persist_canvas_impl(sample_canvas, runs_dir=tmp_path, now=datetime(2025, 1, 2, 3, 4, 6))
    md = (tmp_path / "quote-20250102_030406.md").read_text(encoding="utf-8")
    # should escape the pipe
    assert "Flexible coupling A\\|B variant" in md


def test_persist_canvas_validates_required_sections(tmp_path: Path, sample_canvas: dict):
    bad = dict(sample_canvas)
    bad.pop("pricing")
    with pytest.raises(ValueError):
        persist_canvas_impl(bad, runs_dir=tmp_path, now=datetime(2025, 1, 2, 3, 4, 7))
