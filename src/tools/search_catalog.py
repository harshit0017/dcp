from agents import function_tool
import pandas as pd
from pathlib import Path
from typing import TypedDict, Optional, List, Tuple, Literal
import math


class CatalogMatch(TypedDict):
    family: str
    motor_hp: float
    impeller_code: str
    gpm_range: str
    head_range: str


class NearestSuggestion(TypedDict, total=False):
    """Provided only when no exact matches are found."""
    candidate: CatalogMatch
    distance: float
    deltas: dict  # {"gpm": {"delta": float, "position": "below"|"above"|"inside"},
                  #  "head_ft": {"delta": float, "position": "below"|"above"|"inside"}}
    rationale: str


class SearchResult(TypedDict, total=False):
    matches: List[CatalogMatch]
    recommendation: Optional[CatalogMatch]
    count: int
    nearest_suggestion: NearestSuggestion  # present only if count == 0


def _parse_range(s: str) -> Tuple[float, float]:
    try:
        lo_str, hi_str = s.split("-")
        return float(lo_str.strip()), float(hi_str.strip())
    except Exception as e:
        raise ValueError(f"Invalid range string '{s}': {e}") from e


def _default_data_dir() -> Path:
    # project_root/src/tools/search_catalog.py → project_root/data
    return Path(__file__).resolve().parents[2] / "data"


def _delta_to_range(value: float, lo: float, hi: float) -> Tuple[float, Literal["below","above","inside"]]:
    if value < lo:
        return lo - value, "below"
    if value > hi:
        return value - hi, "above"
    return 0.0, "inside"


def search_catalog_impl(gpm: float, head_ft: float, data_dir: Path | None = None) -> SearchResult:
    """
    PURE implementation (no decorators). Tests should call THIS function.

    Returns:
        {
          "matches": [...],
          "recommendation": CatalogMatch|None,
          "count": int,
          "nearest_suggestion": {...}  # only if count==0
        }
    """
    # ---- Input validation ----
    if gpm is None or head_ft is None:
        raise ValueError("Both 'gpm' and 'head_ft' are required.")
    if not (isinstance(gpm, (int, float)) and isinstance(head_ft, (int, float))):
        raise TypeError("'gpm' and 'head_ft' must be numeric.")
    if gpm <= 0 or head_ft <= 0:
        raise ValueError("'gpm' and 'head_ft' must be positive numbers.")

    data_dir = data_dir or _default_data_dir()
    csv_path = data_dir / "flow_head_map.csv"
    if not csv_path.exists():
        raise FileNotFoundError(f"Catalog file not found at {csv_path}")

    df = pd.read_csv(csv_path)

    required_cols = {"gpm_range", "head_range", "family", "motor_hp", "impeller_code"}
    missing = required_cols.difference(df.columns)
    if missing:
        raise ValueError(f"Missing required columns in flow_head_map.csv: {', '.join(sorted(missing))}")

    # ---- Exact matches ----
    matches: List[CatalogMatch] = []
    scored_rows: List[Tuple[float, float, str, CatalogMatch, dict]] = []  # (distance, hp, family, match, deltas)
    for _, row in df.iterrows():
        g_lo, g_hi = _parse_range(str(row["gpm_range"]))
        h_lo, h_hi = _parse_range(str(row["head_range"]))

        in_gpm = (g_lo <= gpm <= g_hi)
        in_head = (h_lo <= head_ft <= h_hi)

        motor_hp_val = float(row["motor_hp"])
        cm: CatalogMatch = {
            "family": str(row["family"]),
            "motor_hp": motor_hp_val,
            "impeller_code": str(row["impeller_code"]),
            "gpm_range": str(row["gpm_range"]),
            "head_range": str(row["head_range"]),
        }

        if in_gpm and in_head:
            matches.append(cm)

        # Precompute deltas for possible nearest suggestion
        d_gpm, pos_g = _delta_to_range(gpm, g_lo, g_hi)
        d_head, pos_h = _delta_to_range(head_ft, h_lo, h_hi)
        dist = math.hypot(d_gpm, d_head)
        deltas = {
            "gpm": {"delta": d_gpm, "position": pos_g},
            "head_ft": {"delta": d_head, "position": pos_h},
        }
        scored_rows.append((dist, motor_hp_val, cm["family"], cm, deltas))

    matches.sort(key=lambda x: x["motor_hp"])
    recommendation: Optional[CatalogMatch] = matches[0] if matches else None

    result: SearchResult = {
        "matches": matches,
        "recommendation": recommendation,
        "count": len(matches),
    }

    # ---- Nearest suggestion when no exact match ----
    if not matches and scored_rows:
        # Choose smallest distance; tie-break by lower HP then family name
        scored_rows.sort(key=lambda t: (t[0], t[1], t[2]))
        best_dist, best_hp, _, best_match, deltas = scored_rows[0]

        # Build a human-readable rationale
        parts = []
        for dim in ("gpm", "head_ft"):
            info = deltas[dim]
            if info["position"] != "inside":
                parts.append(f"{dim} is {info['position']} by {info['delta']:.1f}")
        rationale = " ; ".join(parts) if parts else "Closest table band by Euclidean distance."

        result["nearest_suggestion"] = {
            "candidate": best_match,
            "distance": float(best_dist),
            "deltas": deltas,
            "rationale": rationale,
        }

    return result


# ---- Tool wrapper that calls the pure impl ----
@function_tool
def search_catalog(gpm: float, head_ft: float) -> SearchResult:
    """
    TOOL entrypoint used by the agent. Keeps the exact tool signature.
    """
    return search_catalog_impl(gpm=gpm, head_ft=head_ft, data_dir=None)
