"""Complete quote generation pipeline orchestrating all tools."""
from typing import Dict, Any, Optional

from src.models.config import (
    PumpRequirements,
    PumpConfiguration,
    CustomerInfo,
    CPQCanvas,
    BOMLineItem,
    Pricing,
)
from src.tools.search_catalog import search_catalog_impl
from src.tools.validate_constraints import validate_constraints_impl
from src.tools.bom_expander import expand_bom_impl
from src.tools.price_calculator import calculate_pricing_impl
from src.tools.persist_canvas import persist_canvas_impl


def _choose_material(req: PumpRequirements) -> str:
    """Choose pump material based on fluid and environment."""
    if req.environment == "ATEX":
        return "Stainless"
    if req.fluid:
        lowered = req.fluid.lower()
        if any(marker in lowered for marker in [
            "chemical", "acid", "caustic", "hydrocarbon",
            "solvent", "brine", "corrosive",
        ]):
            return "Stainless"
    return "CastIron"


def _choose_seal(req: PumpRequirements) -> str:
    """Choose seal type based on environment and maintenance preference."""
    if req.environment == "ATEX" or req.maintenance_preference == "low_maintenance":
        return "Mechanical"
    return "Packing"


def _choose_mount(motor_hp: float, req: PumpRequirements) -> str:
    """Choose mount type based on motor size and environment."""
    if req.environment == "ATEX":
        return "Base"
    return "CloseCoupled" if motor_hp <= 7.5 else "Base"


def _build_rationale(req: PumpRequirements, cfg: PumpConfiguration) -> str:
    """Build human-readable configuration rationale."""
    parts = [
        f"Selected {cfg.family} family to cover {req.gpm:g} GPM at {req.head_ft:g} ft.",
        f"Motor sized at {cfg.motor_hp:g} HP for available power {cfg.voltage}.",
        f"Material {cfg.material} and {cfg.seal_type} seal chosen for {req.environment} / {req.fluid} duty.",
        f"Mount option {cfg.mount} matched to motor size and environment.",
    ]
    return " ".join(parts)


def generate_quote_impl(
    customer_name: str,
    company_name: str,
    requirements: Dict[str, Any],
    existing_pricing: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Complete quote generation pipeline using all tools in src/tools.

    Pipeline steps:
    1. search_catalog_impl() - Find matching pump
    2. Build configuration with material/seal/mount logic
    3. validate_constraints_impl() - Check business rules
    4. expand_bom_impl() - Generate bill of materials
    5. calculate_pricing_impl() - Calculate pricing with discounts
    6. persist_canvas_impl() - Save quote to file

    Returns:
        Dict with one of these statuses:
        - {"status": "success", "canvas_path": "...", "pricing": {...}, ...}
        - {"status": "no_match"}
        - {"status": "no_exact_match", "nearest": {...}}
        - {"status": "invalid", "violations": [...], "configuration": {...}}
    """
    # Parse requirements
    req = PumpRequirements.model_validate(requirements)

    # STEP 1: Search catalog using search_catalog_impl
    catalog_result = search_catalog_impl(req.gpm, req.head_ft)
    recommendation = catalog_result.get("recommendation")

    if not recommendation:
        # No pump found in catalog
        suggestion = catalog_result.get("nearest_suggestion")
        if suggestion:
            return {
                "status": "no_exact_match",
                "nearest": suggestion,
            }
        return {"status": "no_match"}

    # STEP 2: Build configuration with business logic
    motor_hp = float(recommendation["motor_hp"])
    material = _choose_material(req)
    seal = _choose_seal(req)
    mount = _choose_mount(motor_hp, req)

    config = PumpConfiguration(
        family=recommendation["family"],
        motor_hp=motor_hp,
        voltage=req.power,
        seal_type=seal,
        material=material,
        mount=mount,
        impeller=recommendation["impeller_code"],
        atex=req.environment == "ATEX",
    )

    rationale = _build_rationale(req, config)

    # STEP 3: Validate configuration using validate_constraints_impl
    validation = validate_constraints_impl(config.model_dump())

    if not validation.get("ok"):
        # Configuration violates business rules
        return {
            "status": "invalid",
            "violations": validation.get("violations", []),
            "configuration": config.model_dump(),
            "rationale": rationale,
        }

    # STEP 4: Expand BOM using expand_bom_impl
    bom_result = expand_bom_impl(config.model_dump())
    bom_items = [BOMLineItem.model_validate(item) for item in bom_result["bom"]]

    # STEP 5: Calculate pricing using calculate_pricing_impl
    discount_pct = None
    if existing_pricing and isinstance(existing_pricing, dict):
        discount_pct = existing_pricing.get("discount_pct")

    pricing = calculate_pricing_impl(
        list_total=bom_result["total"],
        discount_pct=discount_pct,
    )
    pricing_obj = Pricing.model_validate(pricing)

    # STEP 6: Persist canvas using persist_canvas_impl
    customer = CustomerInfo(name=customer_name, company=company_name)

    canvas = CPQCanvas(
        customer=customer,
        requirements=req,
        configuration=config,
        rationale=rationale,
        bom=bom_items,
        pricing=pricing_obj,
        open_questions=[],
        next_steps=[],
    )

    canvas_path = persist_canvas_impl(canvas)

    # Return complete success result
    return {
        "status": "success",
        "canvas_path": canvas_path,
        "configuration": config.model_dump(),
        "bom": bom_result["bom"],
        "bom_total": bom_result["total"],
        "pricing": pricing,
        "rationale": rationale,
    }


# Export the implementation function directly - no @function_tool decorator
# The decorator will be applied in cpq_agents.py where it's used
def generate_quote(
    customer_name: str,
    company_name: str,
    requirements: Dict[str, Any],
    existing_pricing: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Generate a complete pump quote by running the full pipeline.

    This tool orchestrates all quote generation steps:
    1. Searches pump catalog for matching configuration
    2. Builds complete configuration with optimal settings
    3. Validates configuration against business rules
    4. Generates bill of materials
    5. Calculates pricing with discounts
    6. Saves quote document to file

    Args:
        customer_name: Customer's name
        company_name: Customer's company name
        requirements: Dict with gpm, head_ft, fluid, power, environment, maintenance_preference
        existing_pricing: Optional dict with discount_pct from previous quote

    Returns:
        Dict with status and results:

        On success:
        {
            "status": "success",
            "canvas_path": "/path/to/quote.json",
            "configuration": {...},
            "bom": [...],
            "bom_total": 3500.00,
            "pricing": {"list_total": 3500.00, "discount_pct": 20.0, ...},
            "rationale": "Selected P100 family..."
        }

        On validation failure:
        {
            "status": "invalid",
            "violations": ["230V single-phase power requires motor HP <= 3"],
            "configuration": {...},
            "rationale": "Selected P100 family..."
        }

        On no match:
        {"status": "no_match"}
        or
        {"status": "no_exact_match", "nearest": {...}}
    """
    return generate_quote_impl(customer_name, company_name, requirements, existing_pricing)
