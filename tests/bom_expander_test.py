import pytest
from pathlib import Path
from src.tools.bom_expander import expand_bom_impl


# ----------------------------------------------------------------------
# Fixture: points to your existing /data directory in the repo
# ----------------------------------------------------------------------

@pytest.fixture(scope="session")
def data_dir() -> Path:
    """
    Locate the existing /data directory containing bom_rules.json.
    """
    root = Path(__file__).resolve().parents[1]  # go up from /tests
    data = root / "data"
    assert (data / "bom_rules.json").exists(), f"Missing bom_rules.json in {data}"
    return data


# ----------------------------------------------------------------------
# Utility
# ----------------------------------------------------------------------

def _assert_has_line(items, sku, unit_price):
    found = [i for i in items if i["sku"] == sku]
    assert found, f"SKU {sku} not found in BOM"
    line = found[0]
    assert line["unit_price"] == unit_price
    assert line["ext_price"] == unit_price
    assert line["qty"] == 1


# ----------------------------------------------------------------------
# Scenario Tests (S1–S3)
# ----------------------------------------------------------------------

def test_s1_budget(data_dir):
    """S1 – Small, budget (non-ATEX)"""
    cfg = {
        "family": "P100",
        "motor_hp": 3,
        "voltage": "230V_1ph",
        "seal_type": "Packing",
        "material": "CastIron",
        "mount": "CloseCoupled",
        "impeller": "IMP-100-S",
        "atex": False,
    }

    res = expand_bom_impl(cfg, data_dir=data_dir)
    items = res["bom"]

    assert len(items) == 8
    _assert_has_line(items, "PUMP-CASING-P100-CastIron", 700)
    _assert_has_line(items, "IMP-100-S", 200)
    _assert_has_line(items, "MTR-3HP-230-1", 500)
    _assert_has_line(items, "SEAL-PACK-CI", 80)
    _assert_has_line(items, "MNT-CC", 120)
    _assert_has_line(items, "CPL-STD", 90)
    _assert_has_line(items, "FST-KIT", 40)
    _assert_has_line(items, "PAINT-IND", 35)

    assert res["total"] == 1765


def test_s2_low_maintenance(data_dir):
    """S2 – Medium, low maintenance (non-ATEX)"""
    cfg = {
        "family": "P100",
        "motor_hp": 5,
        "voltage": "460V_3ph",
        "seal_type": "Mechanical",
        "material": "CastIron",
        "mount": "CloseCoupled",
        "impeller": "IMP-120-M",
        "atex": False,
    }

    res = expand_bom_impl(cfg, data_dir=data_dir)
    items = res["bom"]

    assert len(items) == 8
    _assert_has_line(items, "PUMP-CASING-P100-CastIron", 700)
    _assert_has_line(items, "IMP-120-M", 300)
    _assert_has_line(items, "MTR-5HP-460-3", 800)
    _assert_has_line(items, "SEAL-MECH-CI", 300)
    _assert_has_line(items, "MNT-CC", 120)
    _assert_has_line(items, "CPL-STD", 90)
    _assert_has_line(items, "FST-KIT", 40)
    _assert_has_line(items, "PAINT-IND", 35)

    assert res["total"] == 2385


def test_s3_atex(data_dir):
    """S3 – ATEX environment"""
    cfg = {
        "family": "P200",
        "motor_hp": 10,
        "voltage": "460V_3ph",
        "seal_type": "Mechanical",
        "material": "Stainless",
        "mount": "Base",
        "impeller": "IMP-180-XL",
        "atex": True,
    }

    res = expand_bom_impl(cfg, data_dir=data_dir)
    items = res["bom"]

    assert len(items) == 9
    _assert_has_line(items, "PUMP-CASING-P200-Stainless", 1600)
    _assert_has_line(items, "IMP-180-XL", 600)
    _assert_has_line(items, "MTR-10HP-460-3", 1500)
    _assert_has_line(items, "SEAL-MECH-SS", 350)
    _assert_has_line(items, "MNT-BASE", 200)
    _assert_has_line(items, "CPL-STD", 90)
    _assert_has_line(items, "FST-KIT", 40)
    _assert_has_line(items, "PAINT-IND", 35)
    _assert_has_line(items, "ATEX-PKG", 1000)

    assert res["total"] == 5415


# ----------------------------------------------------------------------
# Negative Cases
# ----------------------------------------------------------------------

def test_missing_key_raises(data_dir):
    cfg = {
        "family": "P100",
        "motor_hp": 5,
        "voltage": "460V_3ph",
        "seal_type": "Mechanical",
        "material": "CastIron",
        "mount": "CloseCoupled",
        "impeller": "IMP-NOT-REAL",
        "atex": False,
    }
    with pytest.raises(KeyError):
        expand_bom_impl(cfg, data_dir=data_dir)


def test_missing_bom_rules_file(tmp_path):
    data = tmp_path / "data"
    data.mkdir(parents=True)
    with pytest.raises(FileNotFoundError):
        expand_bom_impl({}, data_dir=data)
