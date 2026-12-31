"""PDF session report with ReportLab. Missing values are printed as n/a."""

from __future__ import annotations

from datetime import datetime
from io import BytesIO
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Image as RLImage
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from config import ADVISORY_TEXT, GAIT_METRICS, LOGO_PATH, SESSION_STATUS_LABELS

SIDE_LABELS = {"both": "", "left": " (left)", "right": " (right)"}


def _measurement_rows(session: dict[str, Any], previous: dict[str, Any] | None) -> list[list[str]]:
    rows = [["Parameter", "Measured Value", "How Measured", "Change vs. Previous"]]
    for metric, (label, unit, decimals) in GAIT_METRICS.items():
        for side, side_label in SIDE_LABELS.items():
            item = session["measurements"].get((metric, side))
            if item is None and side != "both":
                continue
            value = item["value"] if item else None
            old = previous["measurements"].get((metric, side), {}).get("value") if previous else None
            rows.append(
                [
                    label + side_label,
                    "n/a" if value is None else f"{value:.{decimals}f} {unit}",
                    (item or {}).get("method") or "n/a",
                    "n/a" if value is None or old is None else f"{value - old:+.{decimals}f} {unit}",
                ]
            )
    return rows


def generate_gait_report_pdf(
    mr_number: str, full_name: str, session: dict[str, Any], previous: dict[str, Any] | None = None
) -> tuple[bytes, str]:
    """Build the report of one session and return (pdf_bytes, file_name)."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        rightMargin=0.65 * inch,
        leftMargin=0.65 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.6 * inch,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "GGTitle",
        parent=styles["Heading1"],
        fontSize=18,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "GGSub",
        parent=styles["Normal"],
        fontSize=9.5,
        textColor=colors.HexColor("#0F766E"),
        spaceAfter=12,
    )
    section_style = ParagraphStyle(
        "GGSection",
        parent=styles["Heading2"],
        fontSize=12.5,
        textColor=colors.HexColor("#0F766E"),
        spaceBefore=12,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "GGBody",
        parent=styles["Normal"],
        fontSize=9.8,
        leading=14,
        textColor=colors.HexColor("#1E293B"),
    )

    elements: list[Any] = []

    logo = (
        RLImage(str(LOGO_PATH), width=0.55 * inch, height=0.55 * inch) if LOGO_PATH.exists() else ""
    )
    heading = [
        Paragraph("<b>GaitGuard Session Report</b>", title_style),
        Paragraph(
            f"Session #{session['id']} &nbsp;|&nbsp; Generated: {datetime.now():%Y-%m-%d %H:%M}",
            subtitle_style,
        ),
    ]
    header_table = Table([[logo, heading]], colWidths=[0.7 * inch, 6.4 * inch])
    header_table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    elements.append(header_table)
    elements.append(Paragraph(f"<b>{ADVISORY_TEXT}</b>", body_style))

    elements.append(Paragraph("Patient & Session Overview", section_style))
    duration, fps = session["duration_sec"], session["fps"]
    patient_rows = [
        ["Patient Name", Paragraph(escape(full_name or "n/a"), body_style), "MR Number", mr_number],
        ["Video Uploaded", session["uploaded_at"][:16], "Report Generated", f"{datetime.now():%Y-%m-%d %H:%M}"],
        ["Status", SESSION_STATUS_LABELS[session["status"]], "Video Length",
         "n/a" if duration is None else f"{duration:.1f} s"],
        ["Resolution", session["resolution"] or "n/a", "Frame Rate",
         "n/a" if fps is None else f"{fps:.1f} fps"],
    ]
    p_table = Table(patient_rows, colWidths=[1.35 * inch, 2.25 * inch, 1.35 * inch, 2.15 * inch])
    p_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F1F5F9")),
                ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#F1F5F9")),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(p_table)

    elements.append(Paragraph("Gait Measurements", section_style))
    if session["status"] == "completed":
        cell_style = ParagraphStyle("GGCell", parent=body_style, fontSize=9, leading=11)
        rows = _measurement_rows(session, previous)
        rows = rows[:1] + [[Paragraph(escape(cell), cell_style) for cell in row] for row in rows[1:]]
        m_table = Table(rows, colWidths=[1.8 * inch, 1.5 * inch, 2.2 * inch, 1.6 * inch], repeatRows=1)
        m_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 9),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                    ("PADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        elements.append(m_table)
        if previous:
            elements.append(Spacer(1, 6))
            elements.append(
                Paragraph(
                    f"Compared with session #{previous['id']} from {previous['created_at'][:10]}. "
                    "Changes are plain differences; a physiotherapist must interpret them.",
                    body_style,
                )
            )
    else:
        elements.append(Paragraph(f"{SESSION_STATUS_LABELS[session['status']]}.", body_style))

    elements.append(Paragraph("Physiotherapist Notes", section_style))
    if not session["notes"]:
        elements.append(Paragraph("No physiotherapist notes yet.", body_style))
    for note in session["notes"]:
        text = escape(note["note"]).replace("\n", "<br/>")
        elements.append(Paragraph(f"<i>{escape(note['author'])}, {note['created_at'][:16]}</i>", body_style))
        elements.append(Paragraph(text, body_style))
        elements.append(Spacer(1, 6))

    doc.build(elements)
    return buffer.getvalue(), f"GaitGuard_{mr_number.replace('/', '-')}_session_{session['id']}.pdf"
