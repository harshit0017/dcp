import pytest

# Adjust the import path to where your impl lives
from src.tools.validate_constraints import validate_constraints_impl


def _has_violation(res, text):
    """Helper: True if any violation contains the given text (substring)."""
    return any(text in v for v in res["violations"])


# ------------------------------
# 230V_1ph (Rule 1)
# ------------------------------

def test_230v_allows_hp_le_3():
    cfg = {"motor_hp": 3, "voltage": "230V_1ph"}
    res = validate_constraints_impl(cfg)
    assert res["ok"] is True
    assert res["violations"] == []


def test_230v_violates_hp_gt_3():
    cfg = {"motor_hp": 5, "voltage": "230V_1ph"}
    res = validate_constraints_impl(cfg)
    assert res["ok"] is False
    assert _has_violation(res, "230V single-phase power requires motor HP <= 3")


# ------------------------------
# 460V_3ph (Rule 2)
# ------------------------------

def test_460v_requires_hp_ge_5():
    cfg = {"motor_hp": 5, "voltage": "460V_3ph"}
    res = validate_constraints_impl(cfg)
    assert res["ok"] is True
    assert res["violations"] == []


def test_460v_violates_hp_lt_5():
    cfg = {"motor_hp": 3, "voltage": "460V_3ph"}
    res = validate_constraints_impl(cfg)
    assert res["ok"] is False
    assert _has_violation(res, "460V three-phase power requires motor HP >= 5")


# ------------------------------
# CloseCoupled (Rule 3)
# ------------------------------

def test_close_coupled_allows_hp_le_7_5():
    cfg = {"motor_hp": 7.5, "mount": "CloseCoupled"}
    res = validate_constraints_impl(cfg)
    assert res["ok"] is True
    assert res["violations"] == []


def test_close_coupled_violates_hp_gt_7_5():
    cfg = {"motor_hp": 10, "mount": "CloseCoupled"}
    res = validate_constraints_impl(cfg)
    assert res["ok"] is False
    assert _has_violation(res, "Close-coupled mount requires motor HP <= 7.5")


# ------------------------------
# ATEX bundle (Rule 4)
# ------------------------------

def test_atex_bundle_all_requirements_ok():
    cfg = {
        "motor_hp": 10,
        "voltage": "460V_3ph",
        "seal_type": "Mechanical",
        "material": "Stainless",
        "mount": "Base",
        "atex": True,
    }
    res = validate_constraints_impl(cfg)
    assert res["ok"] is True
    assert res["violations"] == []


@pytest.mark.parametrize(
    "bad_cfg, expected_text",
    [
        (
            {
                "motor_hp": 10, "voltage": "460V_3ph",
                "seal_type": "Mechanical", "material": "CastIron", "mount": "Base", "atex": True,
            },
            "ATEX certification requires Stainless steel material",
        ),
        (
            {
                "motor_hp": 10, "voltage": "460V_3ph",
                "seal_type": "Packing", "material": "Stainless", "mount": "Base", "atex": True,
            },
            "ATEX certification requires Mechanical seal",
        ),
        (
            {
                "motor_hp": 10, "voltage": "230V_1ph",
                "seal_type": "Mechanical", "material": "Stainless", "mount": "Base", "atex": True,
            },
            "ATEX certification requires 460V three-phase power",
        ),
        (
            {
                "motor_hp": 10, "voltage": "460V_3ph",
                "seal_type": "Mechanical", "material": "Stainless", "mount": "CloseCoupled", "atex": True,
            },
            "ATEX certification requires Base mount",
        ),
        (
            {
                "motor_hp": 3, "voltage": "460V_3ph",
                "seal_type": "Mechanical", "material": "Stainless", "mount": "Base", "atex": True,
            },
            "ATEX certification requires motor HP >= 5",
        ),
    ],
)
def test_atex_bundle_individual_violations(bad_cfg, expected_text):
    res = validate_constraints_impl(bad_cfg)
    assert res["ok"] is False
    assert _has_violation(res, expected_text)


# ------------------------------
# Robustness: types & missing keys
# ------------------------------

def test_motor_hp_as_string_is_handled():
    cfg = {"motor_hp": "7.5", "mount": "CloseCoupled"}  # string input
    res = validate_constraints_impl(cfg)
    # 7.5 is allowed for CloseCoupled (boundary)
    assert res["ok"] is True
    assert res["violations"] == []


def test_missing_keys_default_safely():
    # Missing everything; motor_hp defaults to 0. Should NOT crash,
    # may generate violations depending on implied values (none here).
    res = validate_constraints_impl({})
    assert isinstance(res["ok"], bool)
    assert isinstance(res["violations"], list)

    # If voltage is 460V_3ph but motor_hp missing → should violate HP >= 5
    res2 = validate_constraints_impl({"voltage": "460V_3ph"})
    assert res2["ok"] is False
    assert _has_violation(res2, "460V three-phase power requires motor HP >= 5")

    # If mount is CloseCoupled but motor_hp missing (0) → violates HP <= 7.5? No, 0 <= 7.5
    res3 = validate_constraints_impl({"mount": "CloseCoupled"})
    assert res3["ok"] is True
    assert res3["violations"] == []
