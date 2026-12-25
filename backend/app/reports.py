"""PDF report generation (reportlab). AI content and physician content are always visually separated."""
import io
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

NAVY, TEAL, GREY = colors.HexColor("#0b2545"), colors.HexColor("#0e7c86"), colors.HexColor("#5b6b7c")


def _p(text, style):
    return Paragraph(escape(text or "—").replace("\n", "<br/>"), style)


def build_pdf(body: dict, status: str) -> bytes:
    ss = getSampleStyleSheet()
    base = ParagraphStyle("b", parent=ss["BodyText"], fontSize=10, leading=14)
    h = ParagraphStyle("h", parent=ss["Heading2"], textColor=NAVY, fontSize=12, spaceBefore=10, spaceAfter=4)
    small = ParagraphStyle("s", parent=base, fontSize=8.5, textColor=GREY, leading=11)
    title = ParagraphStyle("t", parent=ss["Title"], textColor=NAVY, fontSize=20, alignment=0)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
                            title=f"Medical report {body.get('case_code', '')}")
    s = [Paragraph("Medical Imaging Report", title)]
    if status != "published":
        s.append(Paragraph("<font color='#b45309'><b>DRAFT. Not yet published to the patient.</b></font>", base))
    info = [["Case ID", body.get("case_code"), "Report date", body.get("report_date")],
            ["Patient", body.get("patient_name") or "—", "Patient ID", body.get("patient_code")],
            ["Examination", f"{body.get('modality') or '—'} / {body.get('specialty') or '—'}", "Exam date", body.get("imaging_date") or "—"],
            ["Physician", body.get("doctor_name"), "Specialty", body.get("doctor_specialty")]]
    t = Table([[_p(str(c), small if i % 2 == 0 else base) for i, c in enumerate(r)] for r in info], colWidths=[28 * mm, 58 * mm, 28 * mm, 58 * mm])
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.lightgrey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    s += [t, Spacer(1, 6), HRFlowable(color=TEAL, thickness=1.2, width="100%")]

    s.append(Paragraph("A. AI-generated preliminary information (unverified)", h))
    ai = body.get("ai") or {}
    s.append(_p(ai.get("summary") or "No AI findings are available for this case.", base))
    s.append(_p("Research prototype output. Not clinically validated and not a diagnosis. Reviewed by the physician as noted below.", small))
    s.append(_p(f"Physician review of AI output: {ai.get('review_label', 'Not reviewed')}" + (f". {ai['review_note']}" if ai.get("review_note") else ""), base))

    s.append(Paragraph("B. Doctor-confirmed findings", h))
    s.append(_p(body.get("findings"), base))
    s.append(Paragraph("C. Final physician assessment", h))
    s.append(_p(body.get("assessment"), base))
    s.append(Paragraph("Recommendations", h))
    s.append(_p(body.get("recommendations"), base))
    s.append(Paragraph("Follow-up", h))
    s.append(_p(body.get("followup"), base))
    if body.get("report_text"):
        s.append(Paragraph("Additional report text", h))
        s.append(_p(body["report_text"], base))
    s += [Spacer(1, 14), HRFlowable(color=colors.lightgrey, width="100%"),
          _p(f"Signed electronically by {body.get('doctor_name')} ({body.get('doctor_qualifications') or 'qualifications not provided'}). "
             "This report was produced on a student engineering prototype. It is not a substitute for in-person medical care.", small)]
    doc.build(s)
    return buf.getvalue()
