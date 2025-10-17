from agents import function_tool
from typing import TypedDict, List


class PumpConfig(TypedDict, total=False):
    """Pump configuration schema."""
    family: str
    motor_hp: float
    voltage: str
    seal_type: str
    material: str
    mount: str
    atex: bool


class ValidationResult(TypedDict):
    """Validation result schema."""
    ok: bool
    violations: List[str]


def validate_constraints_impl(config: PumpConfig) -> ValidationResult:
    """
    Pure implementation to validate pump configuration against business rules.
    (Use this for tests)
    """
    violations = []

    # Safe normalization
    motor_hp = float(config.get("motor_hp", 0) or 0)
    voltage = config.get("voltage", "")
    mount = config.get("mount", "")
    atex = bool(config.get("atex", False))
    material = config.get("material", "")
    seal_type = config.get("seal_type", "")

    # Rule 1: 230V_1ph requires motor HP <= 3
    if voltage == "230V_1ph" and motor_hp > 3:
        violations.append("230V single-phase power requires motor HP <= 3")

    # Rule 2: 460V_3ph requires motor HP >= 5
    if voltage == "460V_3ph" and motor_hp < 5:
        violations.append("460V three-phase power requires motor HP >= 5")

    # Rule 3: CloseCoupled requires motor HP <= 7.5
    if mount == "CloseCoupled" and motor_hp > 7.5:
        violations.append("Close-coupled mount requires motor HP <= 7.5")

    # Rule 4: ATEX bundle rules
    if atex:
        if material != "Stainless":
            violations.append("ATEX certification requires Stainless steel material")
        if seal_type != "Mechanical":
            violations.append("ATEX certification requires Mechanical seal")
        if voltage != "460V_3ph":
            violations.append("ATEX certification requires 460V three-phase power")
        if mount != "Base":
            violations.append("ATEX certification requires Base mount")
        if motor_hp < 5:
            violations.append("ATEX certification requires motor HP >= 5")

    return {
        "ok": len(violations) == 0,
        "violations": violations,
    }


@function_tool
def validate_constraints(config: PumpConfig) -> ValidationResult:
    """Tool entrypoint (used by the agent)."""
    return validate_constraints_impl(config)
