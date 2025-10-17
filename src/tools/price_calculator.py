from agents import function_tool
import json
from pathlib import Path
from typing import TypedDict


class PricingResult(TypedDict):
    """Pricing calculation result schema."""
    list_total: float
    discount_pct: float
    discount_amount: float
    net_total: float



def calculate_pricing_impl(list_total: float, discount_pct: float | None = None) -> PricingResult:
    """Calculate final pricing with discounts.

    Args:
        list_total: Total list price from BOM
        discount_pct: Discount percentage (optional, uses default from pricing_rules.json if not provided)

    Returns:
        Dictionary with list_total, discount_pct, discount_amount, net_total
    """
    # Load default discount from pricing rules if not provided
    if discount_pct is None:
        pricing_rules_path = Path(__file__).parent.parent.parent / "data" / "pricing_rules.json"
        with open(pricing_rules_path, 'r') as f:
            pricing_rules = json.load(f)
        discount_pct = pricing_rules.get('default_discount_pct', 20.0)

    discount_amount = list_total * (discount_pct / 100)
    net_total = list_total - discount_amount

    return {
        'list_total': round(list_total, 2),
        'discount_pct': discount_pct,
        'discount_amount': round(discount_amount, 2),
        'net_total': round(net_total, 2)
    }

@function_tool
def calculate_pricing(list_total: float, discount_pct: float | None = None) -> PricingResult:
    """Calculate final pricing with discounts.

    Args:
        list_total: Total list price from BOM
        discount_pct: Discount percentage (optional, uses default from pricing_rules.json if not provided)

    Returns:
        Dictionary with list_total, discount_pct, discount_amount, net_total
    """
    return calculate_pricing_impl(list_total, discount_pct)