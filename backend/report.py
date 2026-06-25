"""
report.py — Generates a downloadable PDF e-KYC verification report,
including captured images, extracted data, face-match score, liveness
result, and an overall pass/fail decision.
"""
import os
from datetime import datetime
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table,
                                TableStyle, Image)


def _decision(face_result: dict, liveness: dict) -> str:
    if face_result.get("match") and liveness.get("live"):
        return "PASS"
    return "FAIL"


def generate_report(out_path: str, *, doc_data: dict, face_result: dict,
                    liveness: dict, doc_image: str, selfie_image: str,
                    reference_id: str) -> str:
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("title", parent=styles["Title"],
                                 fontSize=20, textColor=colors.HexColor("#1a3a5c"))
    h2 = ParagraphStyle("h2", parent=styles["Heading2"],
                        textColor=colors.HexColor("#1a3a5c"), fontSize=13)
    normal = styles["Normal"]

    doc = SimpleDocTemplate(out_path, pagesize=A4,
                            topMargin=20 * mm, bottomMargin=20 * mm)
    story = []

    decision = _decision(face_result, liveness)
    badge_color = colors.HexColor("#1a7f3c") if decision == "PASS" else colors.HexColor("#b3261e")

    story.append(Paragraph("e-KYC Verification Report", title_style))
    story.append(Spacer(1, 6))
    meta = [
        ["Reference ID", reference_id],
        ["Generated", datetime.now().strftime("%Y-%m-%d %H:%M:%S")],
        ["Document Type", doc_data.get("document_type", "-")],
    ]
    mt = Table(meta, colWidths=[45 * mm, 110 * mm])
    mt.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("TEXTCOLOR", (0, 0), (0, -1), colors.grey),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(mt)
    story.append(Spacer(1, 10))

    # Overall decision badge
    badge = Table([[f"OVERALL RESULT:  {decision}"]], colWidths=[155 * mm])
    badge.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), badge_color),
        ("TEXTCOLOR", (0, 0), (-1, -1), colors.white),
        ("FONTSIZE", (0, 0), (-1, -1), 14),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(badge)
    story.append(Spacer(1, 16))

    # Extracted data
    story.append(Paragraph("Extracted Document Data", h2))
    if doc_data.get("document_type") == "PASSPORT":
        rows = [
            ["Name", doc_data.get("name") or "-"],
            ["Passport Number", doc_data.get("passport_number") or "-"],
            ["Nationality", doc_data.get("nationality") or "-"],
        ]
    else:
        rows = [
            ["Name", doc_data.get("name") or "-"],
            ["IC Number", doc_data.get("ic_number") or "-"],
        ]
    dt = Table(rows, colWidths=[45 * mm, 110 * mm])
    dt.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.lightgrey),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#1a3a5c")),
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f0f4f8")),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(dt)
    story.append(Spacer(1, 16))

    # Biometric checks
    story.append(Paragraph("Biometric Checks", h2))
    checks = [
        ["Check", "Result", "Detail"],
        ["Face Match",
         "MATCH" if face_result.get("match") else "NO MATCH",
         f"Score: {face_result.get('score', 0)}%"],
        ["Liveness",
         "LIVE" if liveness.get("live") else "NOT LIVE",
         f"Motion: {liveness.get('motion_score', '-')}"],
    ]
    ct = Table(checks, colWidths=[50 * mm, 45 * mm, 60 * mm])
    ct.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1a3a5c")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.lightgrey),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(ct)
    story.append(Spacer(1, 16))

    # Captured images side by side
    story.append(Paragraph("Captured Images", h2))
    img_w = 75 * mm
    img_h = 50 * mm
    doc_img_obj = Image(doc_image, width=img_w, height=img_h) if os.path.exists(doc_image) else Paragraph("No document image", normal)
    selfie_img_obj = Image(selfie_image, width=img_w, height=img_h) if os.path.exists(selfie_image) else Paragraph("No selfie image", normal)
    img_table = Table([
        ["Document", "Selfie"],
        [doc_img_obj, selfie_img_obj],
    ], colWidths=[img_w + 5 * mm, img_w + 5 * mm])
    img_table.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, 0), 10),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#1a3a5c")),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(img_table)
    story.append(Spacer(1, 16))

    disclaimer = ParagraphStyle("disc", parent=normal, fontSize=7.5,
                                textColor=colors.grey)
    story.append(Paragraph(
        "This report was generated by a prototype e-KYC system for "
        "demonstration purposes only. It is not certified for regulated "
        "identity verification. Handle all personal data in accordance with "
        "the Malaysian PDPA 2010.", disclaimer))

    doc.build(story)
    return out_path
