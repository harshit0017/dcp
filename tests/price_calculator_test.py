import pytest
from pathlib import Path
from src.tools.price_calculator import calculate_pricing_impl

@pytest.fixture(scope="session")
def data_dir() -> Path:
    data = Path(__file__).resolve().parents[1] / "data"
    assert (data / "pricing_rules.json").exists()
    return data

def test_pricing_default_discount(data_dir):
    res = calculate_pricing_impl(list_total=5415)
    assert res["discount_pct"] == 20
    assert res["list_total"] == 5415
    assert res["discount_amount"] == pytest.approx(1083.0, abs=1)
    assert res["net_total"] == pytest.approx(4332.0, abs=1)

def test_pricing_custom_discount():
    res = calculate_pricing_impl(list_total=2385, discount_pct=10)
    assert res["discount_pct"] == 10
    assert res["net_total"] == 2146.5
