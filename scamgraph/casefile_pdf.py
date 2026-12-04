"""Render a CaseFile as a printable PDF."""

from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    KeepTogether, PageBreak, Paragraph, Preformatted, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from scamgraph.casefile import CaseFile

INK = colors.HexColor("#1f2937")
MUTED = colors.HexColor("#6b7280")
ACCENT = colors.HexColor("#1d4ed8")
BOX = colors.HexColor("#eff6ff")
GRID = colors.HexColor("#d1d5db")


def _styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("t", parent=base["Title"], fontSize=17, leading=21,
                                textColor=INK, alignment=TA_LEFT, spaceAfter=2),
        "meta": ParagraphStyle("m", parent=base["Normal"], fontSize=8.5, textColor=MUTED),
        "h2": ParagraphStyle("h2", parent=base["Heading2"], fontSize=12.5, textColor=ACCENT,
                             spaceBefore=10, spaceAfter=4),
        "body": ParagraphStyle("b", parent=base["Normal"], fontSize=10, leading=14, textColor=INK),
        "small": ParagraphStyle("s", parent=base["Normal"], fontSize=8, leading=10, textColor=INK),
        "mono": ParagraphStyle("mono", parent=base["Code"], fontSize=7.5, leading=9.5),
    }


def _table(rows, widths, header=True, font=8):
    table = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    style = [("FONTSIZE", (0, 0), (-1, -1), font), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("GRID", (0, 0), (-1, -1), 0.4, GRID),
             ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), INK), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white)]
    table.setStyle(TableStyle(style))
    return table


def render_pdf(case: CaseFile) -> bytes:
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm,
                            title=case.title, author="ScamGraph")
    st = _styles()
    P = lambda text, style="body": Paragraph(text, st[style])  # noqa: E731
    width = A4[0] - 32 * mm
    story = []

    # Page 1: the two-minute read.
    story += [P(case.title, "title"),
              P(f"Case {case.case_id} &nbsp;|&nbsp; generated {case.generated_on:%d %b %Y} "
                f"&nbsp;|&nbsp; {case.assessment}", "meta"), Spacer(1, 6)]
    story += [P("What happened", "h2"), P(case.summary)]
    facts = [[P(f"<b>{k}</b>", "small"), P(v, "small")] for k, v in case.key_facts.items()]
    story += [Spacer(1, 6), _table(facts, [55 * mm, width - 55 * mm], header=False, font=9)]
    actions = [[P(f"<b>{i}.</b>"), P(a)] for i, a in enumerate(case.top_actions, start=1)]
    action_table = Table(actions, colWidths=[8 * mm, width - 20 * mm])
    action_table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    box = Table([[P("<b>Do these three things first</b>")], [action_table]], colWidths=[width])
    box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), BOX),
                             ("BOX", (0, 0), (-1, -1), 0.8, ACCENT),
                             ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6)]))
    story += [Spacer(1, 10), box]
    if case.not_included:
        story += [P("Deliberately not included", "h2"),
                  P("These were touched while investigating but are <b>not</b> part of this "
                    "operation:")]
        story += [P(f"&bull; {label}: {n}", "small") for label, n in case.not_included.items()]
        story += [P(f"&nbsp;&nbsp;e.g. {ex}", "small") for ex in case.not_included_examples]
    if case.flagged_pages:
        story += [P("Note", "h2"),
                  P("Pages containing text aimed at automated tools (e.g. \"ignore previous "
                    "instructions\") were found and treated as data only: "
                    + ", ".join(case.flagged_pages), "small")]

    # Detail pages.
    story += [PageBreak(), P("Timeline", "h2")]
    rows = [["Date", "Event", "Evidence"]] + [
        [f"{e.date:%d %b %Y}", P(e.event, "small"), P(", ".join(e.evidence_ids) or "-", "small")]
        for e in case.timeline]
    story.append(_table(rows, [24 * mm, width - 74 * mm, 50 * mm]))

    story.append(P("Recommended actions by party", "h2"))
    rows = [["#", "Party", "Action", "Covers"]] + [
        [str(a.priority), P(a.party, "small"), P(a.action, "small"), f"{len(a.indicators)} items"]
        for a in sorted(case.actions, key=lambda a: a.priority)]
    story.append(_table(rows, [8 * mm, 42 * mm, width - 72 * mm, 22 * mm]))

    story.append(P("Indicators", "h2"))
    rows = [["Type", "Value (defanged)", "Role", "Seen", "Evidence"]] + [
        [i.type, P(i.value_defanged, "small"), P(i.role, "small"),
         P(f"{i.first_seen:%d %b} - {i.last_seen:%d %b %Y}", "small"),
         P(", ".join(i.evidence_ids), "small")] for i in case.indicators]
    story.append(_table(rows, [18 * mm, 52 * mm, 40 * mm, 30 * mm, width - 140 * mm], font=7.5))

    story += [PageBreak(), P("Draft takedown requests", "h2"),
              P("Drafts only. Review before sending.", "meta")]
    for draft in case.takedown_drafts:
        story.append(KeepTogether([
            P(f"<b>To:</b> {draft.to}<br/><b>Subject:</b> {draft.subject}", "small"),
            Spacer(1, 2), Preformatted(draft.body, st["mono"], maxLineLength=110), Spacer(1, 8)]))

    story.append(P("Limitations", "h2"))
    story += [P(f"&bull; {line}", "small") for line in case.limitations]

    story += [PageBreak(), P("Evidence appendix", "h2")]
    rows = [["ID", "Source", "Observation", "Date"]] + [
        [e.id, e.source, P(f"{e.subject} &rarr; <i>{e.relation}</i> &rarr; {e.object}"
                           + (f" ({e.detail})" if e.detail else ""), "small"),
         f"{e.observed_at:%d %b %Y}"] for e in case.evidence]
    story.append(_table(rows, [18 * mm, 30 * mm, width - 70 * mm, 22 * mm], font=7))

    def footer(canvas, _doc):
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(16 * mm, 8 * mm, f"ScamGraph case {case.case_id} - synthetic data - "
                                          "infrastructure evidence, not a finding of guilt")
        canvas.drawRightString(A4[0] - 16 * mm, 8 * mm, f"Page {_doc.page}")

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
