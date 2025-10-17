from agents import function_tool
from pathlib import Path
from datetime import datetime
import json
from typing import List, Optional
from src.models.config import CPQCanvas, BOMLineItem, Pricing, CustomerInfo, PumpRequirements, PumpConfiguration


def _escape_md(text: str) -> str:
    """Escape Markdown table-breaking pipes."""
    return str(text).replace("|", r"\|")


def _validate_canvas(canvas: CPQCanvas) -> None:
    """Validate CPQCanvas Pydantic model has required fields."""
    if not canvas.customer:
        raise ValueError("Canvas missing customer")
    if not canvas.requirements:
        raise ValueError("Canvas missing requirements")
    if not canvas.configuration:
        raise ValueError("Canvas missing configuration")
    if not canvas.bom or len(canvas.bom) == 0:
        raise ValueError("Canvas.bom must be a non-empty list")
    if not canvas.pricing:
        raise ValueError("Canvas missing pricing")
    if not canvas.rationale:
        raise ValueError("Canvas missing rationale")


def persist_canvas_impl(
    canvas: CPQCanvas,
    runs_dir: Optional[Path] = None,
    now: Optional[datetime] = None,
) -> str:
    """
    Pure implementation; returns the JSON file path as a string.
    Allows overriding runs_dir and timestamp (now) for testability.
    """
    _validate_canvas(canvas)

    ts = (now or datetime.now()).strftime("%Y%m%d_%H%M%S")
    filename_json = f"quote-{ts}.json"
    filename_md = f"quote-{ts}.md"

    runs_dir = runs_dir or (Path(__file__).resolve().parents[2] / "runs")
    runs_dir.mkdir(parents=True, exist_ok=True)

    json_path = runs_dir / filename_json
    md_path = runs_dir / filename_md

    # Write JSON (convert Pydantic model to dict with datetime serialization)
    canvas_dict = canvas.model_dump(mode='json') if hasattr(canvas, 'model_dump') else canvas.dict()
    json_path.write_text(json.dumps(canvas_dict, indent=2, default=str), encoding="utf-8")

    # Build Markdown
    customer = canvas.customer
    req = canvas.requirements
    cfg = canvas.configuration
    pricing = canvas.pricing

    lines: List[str] = []
    lines.append(f"# Quote for {customer.company}\n")
    lines.append(f"**Contact:** {customer.name}\n")

    lines.append("## Requirements\n")
    lines.append(f"- **Flow Rate:** {req.gpm} GPM")
    lines.append(f"- **Head:** {req.head_ft} ft")
    lines.append(f"- **Fluid:** {req.fluid}")
    lines.append(f"- **Power:** {req.power}")
    lines.append(f"- **Environment:** {req.environment}\n")

    lines.append("## Configuration\n")
    lines.append(f"- **Family:** {cfg.family}")
    lines.append(f"- **Motor:** {cfg.motor_hp} HP, {cfg.voltage}")
    lines.append(f"- **Material:** {cfg.material}")
    lines.append(f"- **Seal Type:** {cfg.seal_type}")
    lines.append(f"- **Mount:** {cfg.mount}")
    lines.append(f"- **Impeller:** {cfg.impeller}")
    lines.append(f"- **ATEX:** {'Yes' if cfg.atex else 'No'}\n")

    lines.append("## Rationale\n")
    lines.append(canvas.rationale)
    lines.append("")

    # ---------- Proper Markdown Table for BOM ----------
    lines.append("## Bill of Materials\n")
    items = canvas.bom

    if items:
        headers = ["SKU", "Description", "Qty", "Unit Price ($)", "Ext Price ($)"]
        rows = [
            [
                _escape_md(i.sku),
                _escape_md(i.desc),
                str(int(i.qty)),
                f"{i.unit_price:.2f}",
                f"{i.ext_price:.2f}",
            ]
            for i in items
        ]

        # Column widths for pretty alignment in raw .md
        col_widths = [
            max(len(row[idx]) for row in ([headers] + rows))
            for idx in range(len(headers))
        ]

        def fmt_row(row: List[str]) -> str:
            return "| " + " | ".join(row[i].ljust(col_widths[i]) for i in range(len(headers))) + " |"

        # Header
        lines.append(fmt_row(headers))
        # Separator row with dashes sized to columns
        lines.append("|" + "|".join("-" * (w + 2) for w in col_widths) + "|")
        # Data rows
        for r in rows:
            lines.append(fmt_row(r))
        lines.append("")
    else:
        lines.append("_No BOM items available._\n")

    lines.append("## Pricing\n")
    lines.append(f"- **List Total:** ${pricing.list_total:.2f}")
    lines.append(f"- **Discount:** {pricing.discount_pct}% (${pricing.discount_amount:.2f})")
    lines.append(f"- **Net Total:** ${pricing.net_total:.2f}")
    lines.append("")

    if canvas.open_questions:
        lines.append("## Open Questions\n")
        for q in canvas.open_questions:
            lines.append(f"- {q}")
        lines.append("")

    if canvas.next_steps:
        lines.append("## Next Steps\n")
        for step in canvas.next_steps:
            lines.append(f"- {step}")

    md_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")

    return str(json_path)


@function_tool
def persist_canvas(canvas: CPQCanvas) -> str:
    """Tool entrypoint used by the agent; returns path to saved JSON file."""
    return persist_canvas_impl(canvas)
