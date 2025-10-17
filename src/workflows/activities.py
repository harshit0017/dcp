"""Activities bridging Temporal workflows with the CPQ conversation and tools."""
from __future__ import annotations

from typing import Any, Dict, Optional

from temporalio import activity

from src.agent.cpq_agents import run_agent_turn_async
from src.models.config import (
    BOMLineItem,
    CPQCanvas,
    CustomerInfo,
    PumpConfiguration,
    PumpRequirements,
    Pricing,
)
from src.tools.bom_expander import expand_bom_impl
from src.tools.persist_canvas import persist_canvas_impl
from src.tools.price_calculator import calculate_pricing_impl
from src.tools.search_catalog import search_catalog_impl
from src.tools.validate_constraints import validate_constraints_impl


@activity.defn
async def run_agent_turn(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Execute one conversational turn with the CPQ agent."""
    activity.logger.info("Starting agent turn")
    state_dict = payload["state"]
    user_message: Optional[str] = payload.get("user_message")
    max_turns: int = payload.get("max_turns", 6)

    if user_message:
        # Log only first 100 chars to avoid logging sensitive data
        msg_preview = user_message[:100] + "..." if len(user_message) > 100 else user_message
        activity.logger.info(f"User message: {msg_preview}")

    result = await run_agent_turn_async(
        state_dict=state_dict,
        user_message=user_message,
        max_turns=max_turns,
    )

    activity.logger.info(f"Agent turn completed. Response length: {len(result.get('response', ''))}")
    activity.logger.info(f"Conversation history length: {len(result['state'].get('conversation_history', []))}")

    return {
        "state": result["state"],
        "response": result["response"],
        "done": result["done"],
        "canvas_path": result.get("canvas_path"),
    }


def _choose_material(req: PumpRequirements) -> str:
    if req.environment == "ATEX":
        return "Stainless"
    if req.fluid:
        lowered = req.fluid.lower()
        if any(marker in lowered for marker in [
            "chemical",
            "acid",
            "caustic",
            "hydrocarbon",
            "solvent",
            "brine",
            "corrosive",
        ]):
            return "Stainless"
    return "CastIron"


def _choose_seal(req: PumpRequirements) -> str:
    if req.environment == "ATEX" or req.maintenance_preference == "low_maintenance":
        return "Mechanical"
    return "Packing"


def _choose_mount(motor_hp: float, req: PumpRequirements) -> str:
    if req.environment == "ATEX":
        return "Base"
    return "CloseCoupled" if motor_hp <= 7.5 else "Base"


def _build_rationale(req: PumpRequirements, cfg: PumpConfiguration) -> str:
    parts = [
        f"Selected {cfg.family} family to cover {req.gpm:g} GPM at {req.head_ft:g} ft.",
        f"Motor sized at {cfg.motor_hp:g} HP for available power {cfg.voltage}.",
        f"Material {cfg.material} and {cfg.seal_type} seal chosen for {req.environment} / {req.fluid} duty.",
        f"Mount option {cfg.mount} matched to motor size and environment.",
    ]
    return " ".join(parts)


@activity.defn
async def select_configuration(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Select pump configuration based on requirements."""
    activity.logger.info("Selecting pump configuration")
    req = PumpRequirements.model_validate(payload["requirements"])
    activity.logger.info(f"Requirements: GPM={req.gpm}, Head={req.head_ft}, Fluid={req.fluid}, Env={req.environment}")

    catalog_result = search_catalog_impl(req.gpm, req.head_ft)
    recommendation = catalog_result.get("recommendation")

    if not recommendation:
        suggestion = catalog_result.get("nearest_suggestion")
        if suggestion:
            activity.logger.warning(f"No exact match found. Nearest: {suggestion.get('candidate', {}).get('family')}")
            return {
                "status": "no_exact_match",
                "nearest": suggestion,
            }
        activity.logger.warning("No matching configuration found in catalog")
        return {
            "status": "no_match",
        }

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
    activity.logger.info(f"Configuration selected: {config.family}, {config.motor_hp}HP, {config.material}")

    return {
        "status": "ok",
        "configuration": config.model_dump(),
        "rationale": rationale,
    }


@activity.defn
async def validate_configuration_activity(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Validate configuration and always return structured result (no exceptions).

    Returning violations instead of raising lets the workflow hand the issues
    back to the agent to ask the user for adjustments, avoiding auto-retries.
    """
    activity.logger.info("Validating configuration")
    cfg = PumpConfiguration.model_validate(payload["configuration"])
    result = validate_constraints_impl(cfg.model_dump())

    if result.get("ok"):
        activity.logger.info("Configuration validation passed")
    else:
        violations = result.get("violations", [])
        activity.logger.warning(f"Configuration validation failed: {len(violations)} violations")
        for v in violations:
            activity.logger.warning(f"  - {v}")

    return result


@activity.defn
async def expand_bom_activity(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Expand configuration into bill of materials."""
    activity.logger.info("Expanding BOM")
    cfg = PumpConfiguration.model_validate(payload["configuration"])
    bom_result = expand_bom_impl(cfg.model_dump())
    activity.logger.info(f"BOM generated: {len(bom_result.get('bom', []))} line items, total: ${bom_result.get('total', 0):.2f}")
    return bom_result


@activity.defn
async def calculate_pricing_activity(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Calculate final pricing with discounts."""
    list_total = float(payload["list_total"])
    discount_pct = payload.get("discount_pct")
    activity.logger.info(f"Calculating pricing: list_total=${list_total:.2f}, discount={discount_pct}%")
    pricing = calculate_pricing_impl(list_total=list_total, discount_pct=discount_pct)
    activity.logger.info(f"Pricing calculated: net_total=${pricing.get('net_total', 0):.2f}")
    return pricing


@activity.defn
async def persist_canvas_activity(payload: Dict[str, Any]) -> str:
    """Persist the complete quote canvas to a file."""
    activity.logger.info("Persisting canvas to file")
    customer = CustomerInfo(name=payload["customer_name"], company=payload["company_name"])
    requirements = PumpRequirements.model_validate(payload["requirements"])
    configuration = PumpConfiguration.model_validate(payload["configuration"])
    pricing = Pricing.model_validate(payload["pricing"])
    bom_items = [BOMLineItem.model_validate(item) for item in payload["bom"]]

    canvas = CPQCanvas(
        customer=customer,
        requirements=requirements,
        configuration=configuration,
        rationale=payload["rationale"],
        bom=bom_items,
        pricing=pricing,
        open_questions=payload.get("open_questions", []),
        next_steps=payload.get("next_steps", []),
    )

    file_path = persist_canvas_impl(canvas)
    activity.logger.info(f"Canvas saved to: {file_path}")
    return file_path
