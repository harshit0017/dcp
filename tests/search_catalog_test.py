import csv
import json
from pathlib import Path
import pytest
from src.tools.search_catalog import search_catalog_impl 


@pytest.fixture
def temp_data_dir(tmp_path, monkeypatch):
    """
    Creates a temp directory with a /data/flow_head_map.csv and
    monkeypatches __file__ so search_catalog resolves to this /data path.
    """
    root = tmp_path / "cpq-agent"
    data = root / "data"
    data.mkdir(parents=True)

    # Default dataset (from spec)
    rows = [
        # gpm_range, head_range, family, motor_hp, impeller_code
        ("20-50", "40-80", "P100", "3", "IMP-100-S"),
        ("51-80", "80-120", "P100", "5", "IMP-120-M"),
        ("81-120", "60-140", "P200", "7.5", "IMP-140-L"),
        ("121-150", "100-180", "P200", "10", "IMP-180-XL"),
    ]

    with (data / "flow_head_map.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["gpm_range", "head_range", "family", "motor_hp", "impeller_code"])
        writer.writerows(rows)

    # Make a fake file path three levels deeper than /data so the function's
    # Path(__file__).parent.parent.parent / "data" points to our temp /data
    fake_file = root / "src" / "tools" / "search_catalog.py"
    fake_file.parent.mkdir(parents=True, exist_ok=True)
    fake_file.write_text("# fake file placeholder")

    # Patch the module-level __file__ inside the function's module
    import src.tools.search_catalog as sc  # <-- match the import above
    monkeypatch.setattr(sc, "__file__", str(fake_file))

    return data


def test_s1_small_budget_match(temp_data_dir):
    """
    S1: 40 GPM @ 60 ft → P100, 3 HP, IMP-100-S
    """
    result = search_catalog_impl(gpm=40, head_ft=60)
    assert result["count"] >= 1
    rec = result["recommendation"]
    assert rec is not None
    assert rec["family"] == "P100"
    assert rec["motor_hp"] == 3.0
    assert rec["impeller_code"] == "IMP-100-S"
    # Ensure the ranges really contained the query
    assert "20-50" in rec["gpm_range"]
    assert "40-80" in rec["head_range"]


def test_s2_medium_low_maintenance_match(temp_data_dir):
    """
    S2: 75 GPM @ 100 ft → P100, 5 HP, IMP-120-M
    """
    result = search_catalog_impl(gpm=75, head_ft=100)
    rec = result["recommendation"]
    assert rec is not None
    assert rec["family"] == "P100"
    assert rec["motor_hp"] == 5.0
    assert rec["impeller_code"] == "IMP-120-M"


def test_s3_atex_environment_match(temp_data_dir):
    """
    With top band 121-150 in the fixture, 120/150 has no exact band.
    The tool should return a nearest_suggestion pointing to P200, 10 HP, IMP-180-XL.
    """
    result = search_catalog_impl(gpm=120, head_ft=150)

    # No exact match
    assert result["count"] == 0
    assert result["recommendation"] is None

    # Nearest suggestion is present and correct
    assert "nearest_suggestion" in result
    ns = result["nearest_suggestion"]
    cand = ns["candidate"]

    assert cand["family"] == "P200"
    assert cand["motor_hp"] == 10.0
    assert cand["impeller_code"] == "IMP-180-XL"
    assert cand["gpm_range"] == "121-150"
    assert cand["head_range"] == "100-180"

    # Distance/deltas: gpm 1 below, head inside ⇒ distance = 1.0
    assert ns["deltas"]["gpm"]["position"] == "below"
    assert ns["deltas"]["head_ft"]["position"] == "inside"
    assert ns["deltas"]["gpm"]["delta"] == pytest.approx(1.0)
    assert ns["deltas"]["head_ft"]["delta"] == pytest.approx(0.0)
    assert ns["distance"] == pytest.approx(1.0)



def test_no_match_returns_empty(temp_data_dir):
    """
    Outside all ranges → no matches.
    """
    result = search_catalog_impl(gpm=5, head_ft=20)
    assert result["count"] == 0
    assert result["recommendation"] is None
    assert result["matches"] == []


def test_input_validation_positive_numbers(temp_data_dir):
    with pytest.raises(ValueError):
        search_catalog_impl(gpm=0, head_ft=10)
    with pytest.raises(ValueError):
        search_catalog_impl(gpm=10, head_ft=-1)


def test_input_validation_numeric_types(temp_data_dir):
    with pytest.raises(TypeError):
        search_catalog_impl(gpm="75", head_ft=100)
    with pytest.raises(TypeError):
        search_catalog_impl(gpm=75, head_ft="100")


def test_missing_file_raises(monkeypatch, tmp_path):
    """
    If flow_head_map.csv is missing, we should get FileNotFoundError.
    """
    # Create fake tree without /data/flow_head_map.csv
    root = tmp_path / "cpq-agent"
    fake_file = root / "src" / "tools" / "search_catalog.py"
    fake_file.parent.mkdir(parents=True, exist_ok=True)
    fake_file.write_text("# fake file placeholder")

    import src.tools.search_catalog as sc  # <-- match import at top
    monkeypatch.setattr(sc, "__file__", str(fake_file))

    with pytest.raises(FileNotFoundError):
        search_catalog_impl(gpm=75, head_ft=100)


def test_schema_validation_missing_columns(temp_data_dir, monkeypatch):
    """
    If required columns are missing, raise ValueError.
    """
    # Overwrite CSV with missing 'impeller_code' column
    bad_rows = [
        ("20-50", "40-80", "P100", "3"),
    ]
    with (temp_data_dir / "flow_head_map.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["gpm_range", "head_range", "family", "motor_hp"])  # missing impeller_code
        writer.writerows(bad_rows)

    with pytest.raises(ValueError) as e:
        search_catalog_impl(gpm=40, head_ft=60)

    assert "Missing required columns" in str(e.value)


def test_multiple_matches_selects_lowest_hp(tmp_path, monkeypatch):
    """
    If multiple rows match GPM & head, the tool must pick the lowest HP.
    """
    root = tmp_path / "cpq-agent"
    data = root / "data"
    data.mkdir(parents=True)

    rows = [
        # Two overlapping options that both match 60 GPM @ 90 ft
        ("50-80", "80-100", "P100", "7.5", "IMP-FAKE-HI"),
        ("50-80", "80-100", "P100", "5", "IMP-FAKE-LOW"),
    ]
    with (data / "flow_head_map.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["gpm_range", "head_range", "family", "motor_hp", "impeller_code"])
        writer.writerows(rows)

    fake_file = root / "src" / "tools" / "search_catalog.py"
    fake_file.parent.mkdir(parents=True, exist_ok=True)
    fake_file.write_text("# fake")

    import src.tools.search_catalog as sc  # <-- match import at top
    monkeypatch.setattr(sc, "__file__", str(fake_file))

    result = search_catalog_impl(gpm=60, head_ft=90)
    rec = result["recommendation"]
    assert result["count"] == 2
    assert rec is not None
    # Should pick 5 HP (lowest HP)
    assert rec["motor_hp"] == 5.0
    assert rec["impeller_code"] == "IMP-FAKE-LOW"
