"""Printable scenario report."""

from __future__ import annotations

from io import BytesIO
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Flowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from .. import __version__
from ..labels import (
    distance_basis,
    location_note,
    period_label,
    scenario_sentence,
    signed_km,
)
from ..planning import Plan
from ..scenario import ScenarioResult

_INK = colors.HexColor("#191919")
_MUTED = colors.HexColor("#666666")
_BRAND = colors.HexColor("#0E3D7E")
_BAR = colors.HexColor("#257DE0")
_OVER = colors.HexColor("#DC3C3D")
_RULE = colors.HexColor("#D9DEE5")


class _UtilisationBars(Flowable):
    """Horizontal bar per open depot, with a line at 100% of capacity."""

    def __init__(self, plan: Plan, width: float) -> None:
        super().__init__()
        self.plan, self.width = plan, width
        self.rows = [i for i, is_open in enumerate(plan.open_mask) if is_open]
        self.height = 7 * mm * len(self.rows) + 6 * mm

    def wrap(self, *_: Any) -> tuple[float, float]:
        return self.width, self.height

    def draw(self) -> None:
        canvas, plan = self.canv, self.plan
        left, right = 42 * mm, 16 * mm
        scale = (self.width - left - right) / max(1.1, plan.peak_utilisation)
        canvas.setFont("Helvetica", 8.5)
        for position, i in enumerate(self.rows):
            y = self.height - (position + 1) * 7 * mm
            value = float(plan.utilisation[i])
            canvas.setFillColor(_INK)
            canvas.drawString(0, y + 1.2 * mm, plan.network.depots[i].name)
            over = plan.network.depot_codes[i] in plan.overloaded
            canvas.setFillColor(_OVER if over else _BAR)
            canvas.rect(left, y, value * scale, 4 * mm, stroke=0, fill=1)
            canvas.setFillColor(_INK)
            canvas.drawString(left + value * scale + 1.5 * mm, y + 1 * mm, f"{value:.0%}")
        canvas.setStrokeColor(_MUTED)
        canvas.setDash(4, 3)
        canvas.line(left + scale, 0, left + scale, self.height)
        canvas.setDash()


def _table(rows: list[list[Any]], widths: list[float], numeric_from: int = 1) -> Table:
    table = Table(rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("TEXTCOLOR", (0, 0), (-1, -1), _INK),
                ("TEXTCOLOR", (0, 0), (-1, 0), _BRAND),
                ("LINEBELOW", (0, 0), (-1, 0), 0.8, _BRAND),
                ("LINEBELOW", (0, 1), (-1, -1), 0.25, _RULE),
                ("ALIGN", (numeric_from, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (0, -1), 0),
            ]
        )
    )
    return table


def scenario_pdf(result: ScenarioResult) -> bytes:
    """Summary, depot loads and the list of shops that change depot."""
    plan, base = result.plan, result.baseline
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        title=result.name,
        author="PDS Resilience Platform",
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
    )
    sheet = getSampleStyleSheet()
    title = ParagraphStyle(
        "T",
        parent=sheet["Title"],
        alignment=0,
        fontSize=19,
        leading=23,
        textColor=_BRAND,
        spaceAfter=2,
    )
    heading = ParagraphStyle(
        "H",
        parent=sheet["Heading2"],
        fontSize=12,
        leading=15,
        textColor=_BRAND,
        spaceBefore=12,
        spaceAfter=5,
    )
    body = ParagraphStyle("B", parent=sheet["BodyText"], fontSize=10, leading=14, textColor=_INK)
    small = ParagraphStyle("S", parent=body, fontSize=8, leading=11, textColor=_MUTED)

    comparison = [
        ["Measure", "Baseline plan", "This scenario", "Change"],
        [
            "Direct distance",
            f"{base.direct_km:,.0f} km",
            f"{plan.direct_km:,.0f} km",
            signed_km(result.extra_direct_km),
        ],
        [
            "Delivery distance with pairing",
            f"{base.delivery_km:,.0f} km",
            f"{plan.delivery_km:,.0f} km",
            signed_km(result.extra_delivery_km),
        ],
        ["Busiest open depot", f"{base.peak_utilisation:.0%}", f"{plan.peak_utilisation:.0%}", ""],
        ["Shops that change depot", "", f"{result.moved:,}", ""],
    ]
    depots = [["Depot", "Shops", "Demand (t)", "Capacity (t)", "Used", "Distance (km)"]]
    for row in plan.depot_table().itertuples():
        depots.append(
            [
                row.depot,
                f"{row.shops:,}",
                f"{row.demand_kg / 1000:,.0f}",
                f"{row.capacity_kg / 1000:,.0f}",
                f"{row.utilisation:.0%}" if row.open else "Closed",
                f"{row.direct_km:,.0f}",
            ]
        )

    story: list[Flowable] = [
        Paragraph(escape(result.name), title),
        Paragraph(
            f"{period_label(plan.period)} demand. Response: {result.response.value.lower()}.",
            small,
        ),
        Spacer(1, 4 * mm),
        Paragraph(escape(scenario_sentence(result)), body),
        Paragraph("Compared with the baseline plan", heading),
        _table(comparison, [62 * mm, 37 * mm, 37 * mm, 36 * mm]),
        KeepTogether(
            [
                Paragraph("Share of depot capacity used", heading),
                _UtilisationBars(plan, document.width),
            ]
        ),
        Paragraph("Depots", heading),
        _table(depots, [48 * mm, 20 * mm, 27 * mm, 28 * mm, 22 * mm, 28 * mm]),
    ]

    shops = plan.shop_table(base)
    moved = shops[shops["moved"]].sort_values(["previous_depot", "depot_code", "shop_id"])
    if len(moved):
        rows = [["Shop", "From", "To", "Demand (kg)", "Distance (km)", "Change (km)"]]
        rows += [
            [
                r.shop_id,
                r.previous_depot,
                r.depot_code,
                f"{r.demand_kg:,.0f}",
                f"{r.distance_km:.1f}",
                f"{r.extra_km:+.1f}",
            ]
            for r in moved.itertuples()
        ]
        story += [
            Paragraph(f"Shops that change depot ({len(moved):,})", heading),
            _table(rows, [32 * mm, 22 * mm, 22 * mm, 32 * mm, 32 * mm, 32 * mm], numeric_from=3),
        ]
    story += [
        Spacer(1, 5 * mm),
        Paragraph(
            f"{distance_basis(plan.network)} in kilometres. {location_note(plan.network)} "
            "This is planning support: check road access, stock and staffing before changing any "
            "real allocation.",
            small,
        ),
    ]

    def footer(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(_MUTED)
        canvas.drawString(18 * mm, 10 * mm, f"PDS Resilience Platform {__version__}")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
