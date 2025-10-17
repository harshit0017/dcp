from agents import function_tool
import json
from pathlib import Path
from typing import TypedDict, List, Dict, Any


class BOMLineItem(TypedDict):
    sku: str
    desc: str
    qty: int
    unit_price: float
    ext_price: float


class BOMResult(TypedDict):
    bom: List[BOMLineItem]
    total: float


class PumpConfig(TypedDict, total=False):
    family: str
    motor_hp: int
    voltage: str
    seal_type: str
    material: str
    mount: str
    impeller: str
    atex: bool


def expand_bom_impl(config: PumpConfig, data_dir: Path | None = None) -> BOMResult:
    """Pure implementation for BOM generation (use in tests)."""
    data_dir = data_dir or (Path(__file__).resolve().parents[2] / "data")
    bom_rules_path = data_dir / "bom_rules.json"

    if not bom_rules_path.exists():
        raise FileNotFoundError(f"BOM rules file not found at {bom_rules_path}")

    with open(bom_rules_path, "r") as f:
        bom_rules: Dict[str, Any] = json.load(f)

    bom_items: List[BOMLineItem] = []

    def add_line(sku: str, desc: str, qty: int, price: float):
        bom_items.append({
            "sku": sku,
            "desc": desc,
            "qty": qty,
            "unit_price": price,
            "ext_price": price * qty
        })

    try:
        family = config["family"]
        material = config["material"]

        # Base casing
        base_comp = (
            bom_rules["base_components"][0]
            if isinstance(bom_rules["base_components"], list)
            else bom_rules["base_components"]
        )
        casing_price = base_comp["unit_price"][family][material]
        add_line(f"PUMP-CASING-{family}-{material}",
                 f"Pump casing {family} {material}", 1, casing_price)

        # Impeller
        imp_data = bom_rules["impellers"][config["impeller"]]
        add_line(imp_data["sku"], imp_data["desc"], 1, imp_data["price"])

        # Motor
        motor_key = f"{config['motor_hp']}|{config['voltage']}"
        motor_data = bom_rules["motors"][motor_key]
        add_line(motor_data["sku"], motor_data["desc"], 1, motor_data["price"])

        # Seal kit
        seal_key = f"{config['seal_type']}|{material}"
        seal_data = bom_rules["seal_kits"][seal_key]
        add_line(seal_data["sku"], seal_data["desc"], 1, seal_data["price"])

        # Mount
        mount_data = bom_rules["mounts"][config["mount"]]
        add_line(mount_data["sku"], mount_data["desc"], 1, mount_data["price"])

        # Coupling
        coupling = bom_rules["coupling"]
        add_line(coupling["sku"], coupling["desc"], 1, coupling["price"])

        # Fasteners
        fasteners = bom_rules["fasteners"]
        add_line(fasteners["sku"], fasteners["desc"], 1, fasteners["price"])

        # Finish
        finish = bom_rules["finish"]
        add_line(finish["sku"], finish["desc"], 1, finish["price"])

        # ATEX
        if config.get("atex", False):
            atex = bom_rules["atex"]
            add_line(atex["sku"], atex["desc"], 1, atex["price"])

    except KeyError as e:
        raise KeyError(f"Missing key in BOM rules: {e}") from e

    total = round(sum(i["ext_price"] for i in bom_items), 2)

    return {"bom": bom_items, "total": total}


@function_tool
def expand_bom(config: PumpConfig) -> BOMResult:
    """Tool entrypoint (used by agent)."""
    return expand_bom_impl(config)
