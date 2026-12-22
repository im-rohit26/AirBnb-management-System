from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Optional
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Circle, Drawing, Group, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

NAVY = colors.HexColor("#163459")
GOLD = colors.HexColor("#B87D24")
TEAL = colors.HexColor("#0D6E6E")
SLATE_900 = colors.HexColor("#0F172A")
SLATE_700 = colors.HexColor("#334155")
SLATE_500 = colors.HexColor("#64748B")
SLATE_300 = colors.HexColor("#CBD5E1")
SLATE_200 = colors.HexColor("#E2E8F0")
CARD_BG = colors.HexColor("#F2F5F8")
GLANCE_BG = colors.HexColor("#F8FAFC")
BG_LIGHT = colors.HexColor("#F8FAFC")
BANNER_DUE_BG = colors.HexColor("#FDF8EC")
BANNER_PAID_BG = colors.HexColor("#F0FDF4")
GREEN_BG = colors.HexColor("#DCFCE7")
GREEN_TEXT = colors.HexColor("#166534")
STAMP_GREEN = colors.HexColor("#15803D")
STAMP_ORANGE = colors.HexColor("#C26B22")
STAMP_RED = colors.HexColor("#DC2626")
RED_TEXT = colors.HexColor("#B91C1C")

LEGACY_FOOTER_DEFAULTS = {
    "Please use the invoice number as your payment reference.",
    "Thank you for choosing our property.",
}
DEFAULT_FOOTER_SUBLINE = "We appreciate your booking."
DEFAULT_PAYMENT_TERMS = "Payment due upon check-in unless otherwise agreed."

DEFAULT_LOGO_PATH = Path(__file__).resolve().parent.parent / "assets" / "logo.jpeg"


def _default_logo_bytes() -> Optional[bytes]:
    if DEFAULT_LOGO_PATH.exists():
        return DEFAULT_LOGO_PATH.read_bytes()
    return None


def _esc(val: Any) -> str:
    return escape(str(val or ""))


def _plural(count: int, singular: str, plural: Optional[str] = None) -> str:
    word = singular if count == 1 else (plural or f"{singular}s")
    return f"{count} {word}"


def _fmt_money(amount: Any, symbol: str = "N$") -> str:
    val = Decimal(str(amount or "0.00")).quantize(Decimal("0.01"))
    if val < 0:
        return f"-{symbol} {abs(val):,.2f}"
    return f"{symbol} {val:,.2f}"


def _fmt_date(val: Any) -> str:
    if not val:
        return "—"
    if isinstance(val, (date, datetime)):
        return val.strftime("%d %b %Y")
    try:
        return datetime.fromisoformat(str(val)[:10]).strftime("%d %b %Y")
    except Exception:
        return str(val)


def _resolve_footer_subline(raw_note: Optional[str]) -> str:
    note = (raw_note or "").strip()
    if not note or note in LEGACY_FOOTER_DEFAULTS:
        return DEFAULT_FOOTER_SUBLINE
    return note


def _build_stay_timeline_drawing(
    width: float,
    check_in_label: str,
    check_out_label: str,
    nights_label: str,
) -> Drawing:
    """Draw the horizontal check-in to check-out timeline graphic."""
    height = 17 * mm
    d = Drawing(width, height)
    pad_x = 5 * mm
    line_y = 7.8 * mm
    dot_r = 1.8 * mm

    # Labels above dots
    d.add(
        String(
            pad_x,
            12.8 * mm,
            "CHECK-IN",
            fontName="Helvetica-Bold",
            fontSize=7.5,
            fillColor=NAVY,
        )
    )
    d.add(
        String(
            width - pad_x,
            12.8 * mm,
            "CHECK-OUT",
            fontName="Helvetica-Bold",
            fontSize=7.5,
            fillColor=NAVY,
            textAnchor="end",
        )
    )

    # Horizontal connecting track & centered nights text
    d.add(
        Line(
            pad_x + dot_r,
            line_y,
            width - pad_x - dot_r,
            line_y,
            strokeColor=SLATE_300,
            strokeWidth=1.3,
        )
    )
    d.add(
        String(
            width / 2.0,
            line_y + 1.8 * mm,
            nights_label,
            fontName="Helvetica",
            fontSize=7.5,
            fillColor=SLATE_500,
            textAnchor="middle",
        )
    )

    # Teal endpoint dots
    d.add(
        Circle(
            pad_x + dot_r,
            line_y,
            dot_r,
            fillColor=TEAL,
            strokeColor=TEAL,
            strokeWidth=0,
        )
    )
    d.add(
        Circle(
            width - pad_x - dot_r,
            line_y,
            dot_r,
            fillColor=TEAL,
            strokeColor=TEAL,
            strokeWidth=0,
        )
    )

    # Dates below dots
    d.add(
        String(
            pad_x,
            1.4 * mm,
            check_in_label,
            fontName="Helvetica-Bold",
            fontSize=9.2,
            fillColor=NAVY,
        )
    )
    d.add(
        String(
            width - pad_x,
            1.4 * mm,
            check_out_label,
            fontName="Helvetica-Bold",
            fontSize=9.2,
            fillColor=NAVY,
            textAnchor="end",
        )
    )
    return d


def _build_payment_stamp_drawing(
    width: float,
    payment_status: str,
    amount_paid_str: str,
    balance_due_str: str,
) -> Drawing:
    """Draw a tilted rectangular rubber stamp showing payment status (green/orange/red)."""
    st = (payment_status or "unpaid").lower()
    if st == "paid":
        label = "PAID"
        stamp_color = STAMP_GREEN
    elif st == "partial":
        label = "PARTIAL"
        stamp_color = STAMP_ORANGE
    else:
        label = "UNPAID"
        stamp_color = STAMP_RED

    height = 24 * mm
    d = Drawing(width, height)

    stamp_w = 51 * mm
    stamp_h = 17.5 * mm
    inset = 1.2 * mm

    stamp_group = Group(
        Rect(
            -stamp_w / 2.0,
            -stamp_h / 2.0,
            stamp_w,
            stamp_h,
            rx=2.2 * mm,
            ry=2.2 * mm,
            fillColor=colors.white,
            strokeColor=stamp_color,
            strokeWidth=1.8,
        ),
        Rect(
            -stamp_w / 2.0 + inset,
            -stamp_h / 2.0 + inset,
            stamp_w - (2 * inset),
            stamp_h - (2 * inset),
            rx=1.4 * mm,
            ry=1.4 * mm,
            fillColor=None,
            strokeColor=stamp_color,
            strokeWidth=0.75,
        ),
        String(
            0,
            4.0 * mm,
            "PAYMENT STATUS",
            fontName="Helvetica-Bold",
            fontSize=7.0,
            fillColor=stamp_color,
            textAnchor="middle",
        ),
        String(
            0,
            -2.3 * mm,
            label,
            fontName="Helvetica-Bold",
            fontSize=18.5,
            fillColor=stamp_color,
            textAnchor="middle",
        ),
        String(
            0,
            -6.4 * mm,
            f"PAID: {amount_paid_str}  |  DUE: {balance_due_str}",
            fontName="Helvetica-Bold",
            fontSize=5.9,
            fillColor=stamp_color,
            textAnchor="middle",
        ),
    )
    stamp_group.translate(width - 27.5 * mm, height / 2.0)
    stamp_group.rotate(7)
    d.add(stamp_group)
    return d


def generate_invoice_pdf(
    invoice_data: Dict[str, Any],
    items: List[Dict[str, Any]],
    logo_bytes: Optional[bytes] = None,
) -> bytes:
    """Render EasyStay Namibia's redesigned Accommodation Invoice A4 PDF."""
    buffer = BytesIO()
    prop = invoice_data["property_snapshot"]
    guest = invoice_data["guest_snapshot"]
    stay = invoice_data["stay_snapshot"]
    sym = invoice_data.get("currency_symbol") or "N$"
    resolved_logo = logo_bytes or _default_logo_bytes()

    website = prop.get("website") or "www.easystaynamibia.com"
    prop_name = prop.get("name") or "EasyStay Namibia"
    footer_subline = _resolve_footer_subline(invoice_data.get("footer_note"))

    def _draw_page_chrome(canvas_obj, doc_obj):
        canvas_obj.saveState()
        w, h = A4
        # Full-bleed top navy accent bar
        canvas_obj.setFillColor(NAVY)
        canvas_obj.rect(0, h - 7 * mm, w, 7 * mm, fill=1, stroke=0)

        # Bottom footer divider & text
        canvas_obj.setStrokeColor(SLATE_200)
        canvas_obj.setLineWidth(0.6)
        canvas_obj.line(16 * mm, 20 * mm, w - 16 * mm, 20 * mm)

        canvas_obj.setFont("Helvetica-Bold", 8.5)
        canvas_obj.setFillColor(NAVY)
        canvas_obj.drawString(16 * mm, 15.2 * mm, f"Thank you for choosing {prop_name}.")

        canvas_obj.setFont("Helvetica", 8)
        canvas_obj.setFillColor(SLATE_500)
        canvas_obj.drawString(16 * mm, 10.9 * mm, f"{footer_subline}  |  {website}")
        canvas_obj.restoreState()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=21.5 * mm,
        title=f"Invoice {invoice_data['invoice_number']}",
    )

    styles = getSampleStyleSheet()
    company_title = ParagraphStyle("CompT", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=14.5, textColor=NAVY, leading=17)
    inv_heading = ParagraphStyle("InvH", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=19, textColor=NAVY, leading=21, alignment=TA_RIGHT)
    muted = ParagraphStyle("M", parent=styles["Normal"], fontSize=8.2, textColor=SLATE_500, leading=11.5)
    muted_right = ParagraphStyle("MR", parent=muted, alignment=TA_RIGHT)
    body = ParagraphStyle("B", parent=styles["Normal"], fontSize=8.8, textColor=SLATE_700, leading=12)
    body_bold = ParagraphStyle("BB", parent=body, fontName="Helvetica-Bold", textColor=SLATE_900)
    sec_hdr_teal = ParagraphStyle("SHT", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=7.8, textColor=TEAL, spaceAfter=4)
    sec_hdr_navy = ParagraphStyle("SHN", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=7.8, textColor=NAVY, spaceAfter=4)

    elements: List[Any] = []

    # Header Block: Logo + Company Info (Left) | ACCOMMODATION INVOICE + Meta (Right)
    logo_cell: Any = ""
    if resolved_logo:
        try:
            logo_cell = Image(BytesIO(resolved_logo), width=23 * mm, height=23 * mm, kind="proportional")
        except Exception:
            logo_cell = ""

    reg_parts = []
    if prop.get("registration_no"):
        reg_parts.append(f"Registration No. {_esc(prop['registration_no'])}")
    if prop.get("tax_id"):
        reg_parts.append(f"VAT No.: {_esc(prop['tax_id'])}")
    else:
        reg_parts.append("VAT No.: N/A")

    comp_lines = [
        Paragraph(_esc(prop_name), company_title),
        Paragraph(_esc(prop.get("address", "")), muted),
        Paragraph(f"{_esc(prop.get('city', ''))}, {_esc(prop.get('country', ''))}", muted),
        Paragraph(f"{_esc(prop.get('contact_number', ''))} | {_esc(prop.get('email', ''))}", muted),
        Paragraph(" | ".join(reg_parts), muted),
    ]

    left_brand_tbl = Table([[logo_cell, comp_lines]], colWidths=[26 * mm, 88 * mm])
    left_brand_tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )

    title_line_1 = "ACCOMMODATION"
    title_line_2 = "INVOICE"
    if invoice_data.get("invoice_type") == "revised":
        title_line_1 = "REVISED"
    elif invoice_data.get("invoice_type") == "credit_note":
        title_line_1 = "CREDIT NOTE"
    if invoice_data.get("status") == "void":
        title_line_2 = "INVOICE (VOID)"

    right_header = [
        Paragraph(title_line_1, inv_heading),
        Paragraph(title_line_2, inv_heading),
        Spacer(1, 2 * mm),
        Paragraph(f"Invoice No.: {_esc(invoice_data['invoice_number'])}", muted_right),
        Paragraph(f"Invoice date: {_fmt_date(invoice_data['issue_date'])}", muted_right),
    ]

    header_tbl = Table([[left_brand_tbl, right_header]], colWidths=[114 * mm, 64 * mm])
    header_tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    elements.append(header_tbl)
    elements.append(Spacer(1, 3 * mm))
    elements.append(HRFlowable(width="100%", thickness=1.5, color=GOLD, spaceBefore=0, spaceAfter=5 * mm))

    # BILLED TO & STAY DETAILS Cards
    guest_contact = f"{_esc(guest.get('email') or '—')} &nbsp;|&nbsp; {_esc(guest.get('phone') or '—')}"
    billed_card = Table(
        [
            [Paragraph("BILLED TO", sec_hdr_teal)],
            [Paragraph(f"<b>{_esc(guest.get('full_name', ''))}</b>", ParagraphStyle("GN", parent=body_bold, fontSize=9.5))],
            [Paragraph(_esc(guest.get("address") or "Address on file"), muted)],
            [Paragraph(guest_contact, muted)],
        ],
        colWidths=[86 * mm],
    )
    billed_card.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), CARD_BG),
                ("ROUNDEDCORNERS", [5, 5, 5, 5]),
                ("LEFTPADDING", (0, 0), (-1, -1), 11),
                ("RIGHTPADDING", (0, 0), (-1, -1), 11),
                ("TOPPADDING", (0, 0), (0, 0), 8),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 10),
                ("TOPPADDING", (0, 1), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -2), 2),
            ]
        )
    )

    nights_count = int(stay.get("nights", 1) or 1)
    total_guests = int(stay.get("adults", 1)) + int(stay.get("children", 0))
    stay_prop_label = stay.get("room_summary") or prop_name
    sr_bold = ParagraphStyle("SRB", parent=body_bold, fontSize=8.3, alignment=TA_RIGHT)

    stay_card = Table(
        [
            [Paragraph("STAY DETAILS", sec_hdr_teal), ""],
            [Paragraph("Property", muted), Paragraph(f"<b>{_esc(prop_name)}</b>", sr_bold)],
            [Paragraph("Room / Unit", muted), Paragraph(f"<b>{_esc(stay_prop_label)}</b>", sr_bold)],
            [Paragraph("Check-in", muted), Paragraph(f"<b>{_fmt_date(stay.get('check_in_date'))}</b>", sr_bold)],
            [Paragraph("Check-out", muted), Paragraph(f"<b>{_fmt_date(stay.get('check_out_date'))}</b>", sr_bold)],
            [
                Paragraph("Nights / guests", muted),
                Paragraph(
                    f"<b>{_plural(nights_count, 'night')} / {_plural(total_guests, 'guest')}</b>",
                    sr_bold,
                ),
            ],
        ],
        colWidths=[30 * mm, 56 * mm],
    )
    stay_card.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), CARD_BG),
                ("SPAN", (0, 0), (1, 0)),
                ("ROUNDEDCORNERS", [5, 5, 5, 5]),
                ("LEFTPADDING", (0, 0), (-1, -1), 11),
                ("RIGHTPADDING", (0, 0), (-1, -1), 11),
                ("TOPPADDING", (0, 0), (-1, 0), 8),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 8),
                ("TOPPADDING", (0, 1), (-1, -1), 1.5),
                ("BOTTOMPADDING", (0, 0), (-1, -2), 1.5),
            ]
        )
    )

    cards_wrap = Table([[billed_card, "", stay_card]], colWidths=[86 * mm, 6 * mm, 86 * mm])
    cards_wrap.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    elements.append(cards_wrap)
    elements.append(Spacer(1, 5.5 * mm))

    # Itemized Table (Description | Period | Qty | Rate | Amount)
    stay_period = f"{_fmt_date(stay.get('check_in_date'))} – {_fmt_date(stay.get('check_out_date'))}"
    th_style = ParagraphStyle("TH", parent=body, fontName="Helvetica-Bold", fontSize=8.4, textColor=colors.white)
    th_right = ParagraphStyle("THR", parent=th_style, alignment=TA_RIGHT)
    td_right = ParagraphStyle("TDR", parent=body, fontSize=8.4, alignment=TA_RIGHT)

    tbl_data: List[List[Any]] = [
        [
            Paragraph("Description", th_style),
            Paragraph("Period", th_style),
            Paragraph("Qty", th_right),
            Paragraph("Rate", th_right),
            Paragraph("Amount", th_right),
        ]
    ]

    booking_ref = stay.get("booking_reference") or "-"
    for idx, item in enumerate(items):
        desc_text = f"<b>{_esc(item['description'])}</b>"
        if idx == 0:
            sub_notes = [f"Booking reference: {_esc(booking_ref)}"]
            if invoice_data.get("notes"):
                sub_notes.append(_esc(invoice_data["notes"]))
            desc_text += f"<br/><font size='7.5' color='#64748B'>{' • '.join(sub_notes)}</font>"

        period_val = item.get("period") or (stay_period if item.get("item_type") == "room" else "—")
        qty_val = str(Decimal(str(item.get("quantity", 1))).normalize())
        tbl_data.append(
            [
                Paragraph(desc_text, body),
                Paragraph(_esc(period_val), muted),
                Paragraph(_esc(qty_val), td_right),
                Paragraph(_esc(_fmt_money(item.get("unit_price", 0), sym)), td_right),
                Paragraph(_esc(_fmt_money(item.get("amount", 0), sym)), ParagraphStyle("TDB", parent=td_right, fontName="Helvetica-Bold")),
            ]
        )

    items_tbl = Table(tbl_data, colWidths=[69 * mm, 44 * mm, 11 * mm, 27 * mm, 27 * mm], repeatRows=1)
    items_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("ROUNDEDCORNERS", [4, 4, 4, 4]),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, CARD_BG]),
                ("LINEBELOW", (0, 1), (-1, -1), 0.4, SLATE_200),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, 0), 7),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 7),
                ("TOPPADDING", (0, 1), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 1), (-1, -1), 8),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(items_tbl)
    elements.append(Spacer(1, 5.5 * mm))

    # Banking Details (Left) & Totals Box (Right)
    banking_left = [
        Paragraph("BANKING DETAILS", sec_hdr_navy),
        Paragraph(_esc(prop.get("bank_name") or "FNB Namibia"), muted),
        Paragraph(f"Account name: {_esc(prop.get('bank_account_name') or 'EasyStay Homes')}", muted),
        Paragraph(f"Account number: {_esc(prop.get('bank_account_number') or '64291630943')}", muted),
    ]

    totals_rows: List[List[Any]] = [
        ["Subtotal", _fmt_money(invoice_data["subtotal"], sym)],
    ]
    if Decimal(str(invoice_data.get("discount_amount", 0))) > 0:
        totals_rows.append(["Discount", f"-{_fmt_money(invoice_data['discount_amount'], sym)}"])
    totals_rows.append(["VAT / tax (if applicable)", _fmt_money(invoice_data.get("tax_amount", 0), sym)])
    totals_rows.append(["TOTAL", _fmt_money(invoice_data["total_amount"], sym)])
    total_row_idx = len(totals_rows) - 1

    totals_tbl = Table(totals_rows, colWidths=[48 * mm, 36 * mm])
    totals_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), CARD_BG),
                ("ROUNDEDCORNERS", [5, 5, 5, 5]),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.6),
                ("TEXTCOLOR", (0, 0), (-1, -1), SLATE_500),
                ("FONTNAME", (0, total_row_idx), (-1, total_row_idx), "Helvetica-Bold"),
                ("FONTSIZE", (0, total_row_idx), (-1, total_row_idx), 11.5),
                ("TEXTCOLOR", (0, total_row_idx), (-1, total_row_idx), NAVY),
                ("LINEABOVE", (0, total_row_idx), (-1, total_row_idx), 1.2, GOLD),
                ("TOPPADDING", (0, 0), (-1, -1), 5.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 11),
                ("RIGHTPADDING", (0, 0), (-1, -1), 11),
            ]
        )
    )

    bottom_wrap = Table([[banking_left, totals_tbl]], colWidths=[94 * mm, 84 * mm])
    bottom_wrap.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    elements.append(bottom_wrap)
    elements.append(Spacer(1, 5 * mm))

    # Payment Status Banner Bar (Full Width)
    pay_st_raw = str(invoice_data.get("payment_status", "unpaid")).lower()
    if pay_st_raw == "paid":
        pay_badge = "PAID"
        banner_bg = BANNER_PAID_BG
        accent_col = TEAL
        balance_col = GREEN_TEXT
    elif pay_st_raw == "partial":
        pay_badge = "PARTIAL"
        banner_bg = BANNER_DUE_BG
        accent_col = GOLD
        balance_col = TEAL
    else:
        pay_badge = "DUE"
        banner_bg = BANNER_DUE_BG
        accent_col = GOLD
        balance_col = TEAL

    terms_text = invoice_data.get("terms_and_conditions") or DEFAULT_PAYMENT_TERMS
    due_str = _fmt_date(invoice_data.get("due_date") or stay.get("check_in_date"))

    banner_status_style = ParagraphStyle("BSP", parent=body_bold, fontSize=8.5, textColor=NAVY)
    banner_mid_style = ParagraphStyle("BMP", parent=body, fontSize=8.3, textColor=SLATE_700)
    banner_bal_style = ParagraphStyle("BBP", parent=body_bold, fontSize=8.5, textColor=balance_col, alignment=TA_RIGHT)
    banner_sub_style = ParagraphStyle("BSUB", parent=muted, fontSize=7.8, textColor=SLATE_500)

    banner_rows: List[List[Any]] = [
        [
            Paragraph(f"<b>PAYMENT STATUS: {pay_badge}</b>", banner_status_style),
            Paragraph(f"Amount paid: {_esc(_fmt_money(invoice_data.get('amount_paid', 0), sym))}", banner_mid_style),
            Paragraph(
                f"<b>BALANCE DUE &nbsp;{_esc(_fmt_money(invoice_data.get('outstanding_balance', 0), sym))}</b>",
                banner_bal_style,
            ),
        ],
        [
            Paragraph(f"Payment due: {_esc(due_str)} &nbsp;|&nbsp; {_esc(terms_text)}", banner_sub_style),
            "",
            "",
        ],
    ]
    if invoice_data.get("void_reason"):
        banner_rows.append(
            [
                Paragraph(
                    f"<font color='#B91C1C'><b>Void Reason:</b> {_esc(invoice_data['void_reason'])}</font>",
                    banner_sub_style,
                ),
                "",
                "",
            ]
        )

    banner_tbl = Table(banner_rows, colWidths=[60 * mm, 56 * mm, 62 * mm])
    banner_style = [
        ("BACKGROUND", (0, 0), (-1, -1), banner_bg),
        ("LINEBEFORE", (0, 0), (0, -1), 3.5, accent_col),
        ("SPAN", (0, 1), (2, 1)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 11),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, 0), 7),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 2),
        ("TOPPADDING", (0, 1), (-1, -1), 1.5),
        ("BOTTOMPADDING", (0, -1), (-1, -1), 7),
    ]
    if len(banner_rows) > 2:
        banner_style.append(("SPAN", (0, 2), (2, 2)))
    banner_tbl.setStyle(TableStyle(banner_style))
    elements.append(banner_tbl)
    elements.append(Spacer(1, 4.5 * mm))

    # YOUR STAY AT A GLANCE Card
    card_pad_x = 12
    outer_w = 178 * mm
    inner_w = outer_w - (2 * card_pad_x)
    glance_hdr = Table(
        [
            [
                Paragraph("<b>YOUR STAY AT A GLANCE</b>", ParagraphStyle("GH", parent=sec_hdr_navy, fontSize=8.5, spaceAfter=0)),
                Paragraph(f"Booking reference {_esc(booking_ref)}", ParagraphStyle("GR", parent=muted_right, fontSize=7.8)),
            ]
        ],
        colWidths=[84 * mm, inner_w - 84 * mm],
    )
    glance_hdr.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )

    timeline_drawing = _build_stay_timeline_drawing(
        width=inner_w,
        check_in_label=_fmt_date(stay.get("check_in_date")),
        check_out_label=_fmt_date(stay.get("check_out_date")),
        nights_label=_plural(nights_count, "night"),
    )

    help_contact = f"{_esc(prop.get('contact_number') or '+264 81 723 9999')} &nbsp;|&nbsp; {_esc(prop.get('email') or 'bookings@easystaynamibia.com')}"
    help_box = Table(
        [
            [
                Paragraph(
                    "<b>NEED HELP WITH YOUR STAY OR INVOICE?</b>",
                    ParagraphStyle("HBT", parent=sec_hdr_teal, fontSize=7.8, spaceAfter=0),
                ),
                Paragraph(help_contact, ParagraphStyle("HBC", parent=muted_right, fontSize=7.8, textColor=SLATE_700)),
            ],
            [
                Paragraph(
                    f"Please quote invoice {_esc(invoice_data['invoice_number'])} when making your payment or contacting us.",
                    ParagraphStyle("HBS", parent=muted, fontSize=7.5),
                ),
                "",
            ],
        ],
        colWidths=[86 * mm, inner_w - 86 * mm],
    )
    help_box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                ("BOX", (0, 0), (-1, -1), 0.6, SLATE_200),
                ("ROUNDEDCORNERS", [4, 4, 4, 4]),
                ("SPAN", (0, 1), (1, 1)),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, 0), 7),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 2),
                ("TOPPADDING", (0, 1), (-1, 1), 1),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 7),
            ]
        )
    )

    glance_card = Table(
        [
            [glance_hdr],
            [timeline_drawing],
            [help_box],
        ],
        colWidths=[outer_w],
    )
    glance_card.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), GLANCE_BG),
                ("BOX", (0, 0), (-1, -1), 0.6, SLATE_200),
                ("ROUNDEDCORNERS", [6, 6, 6, 6]),
                ("LEFTPADDING", (0, 0), (-1, -1), card_pad_x),
                ("RIGHTPADDING", (0, 0), (-1, -1), card_pad_x),
                ("TOPPADDING", (0, 0), (0, 0), 8),
                ("BOTTOMPADDING", (0, 0), (0, 0), 4),
                ("TOPPADDING", (0, 1), (0, 1), 1),
                ("BOTTOMPADDING", (0, 1), (0, 1), 6),
                ("TOPPADDING", (0, 2), (0, 2), 1),
                ("BOTTOMPADDING", (0, 2), (0, 2), 8),
            ]
        )
    )
    elements.append(glance_card)
    elements.append(Spacer(1, 2.5 * mm))
    elements.append(
        _build_payment_stamp_drawing(
            width=outer_w,
            payment_status=pay_st_raw,
            amount_paid_str=_fmt_money(invoice_data.get("amount_paid", 0), sym),
            balance_due_str=_fmt_money(invoice_data.get("outstanding_balance", 0), sym),
        )
    )

    doc.build(elements, onFirstPage=_draw_page_chrome, onLaterPages=_draw_page_chrome)
    return buffer.getvalue()


def generate_staff_receipt_pdf(receipt_data: Dict[str, Any], logo_bytes: Optional[bytes] = None) -> bytes:
    """Render a professional A4 Staff Payment Receipt / Wage Statement PDF."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=16 * mm,
        title=f"Payment Receipt {receipt_data['receipt_number']}",
    )
    styles = getSampleStyleSheet()
    prop = receipt_data["property_snapshot"]
    staff = receipt_data["staff_snapshot"]
    pay = receipt_data["payment_snapshot"]
    sym = receipt_data.get("currency_symbol") or "N$"
    resolved_logo = logo_bytes or _default_logo_bytes()

    navy_h = ParagraphStyle("NH", parent=styles["Heading1"], fontSize=17, textColor=NAVY, leading=21)
    muted = ParagraphStyle("M", parent=styles["Normal"], fontSize=8.5, textColor=SLATE_500, leading=12)
    body = ParagraphStyle("B", parent=styles["Normal"], fontSize=9.5, textColor=SLATE_700, leading=13)
    sec_lbl = ParagraphStyle("SL", parent=styles["Normal"], fontSize=8, textColor=TEAL, fontName="Helvetica-Bold")

    elements: List[Any] = []

    left_head: List[Any] = []
    if resolved_logo:
        try:
            left_head.append(Image(BytesIO(resolved_logo), width=22 * mm, height=22 * mm, kind="proportional"))
            left_head.append(Spacer(1, 2 * mm))
        except Exception:
            pass
    left_head.append(Paragraph(f"<b>{prop.get('name', 'EasyStay Namibia')}</b>", body))
    left_head.append(Paragraph(f"{prop.get('address', '')}, {prop.get('city', '')}", muted))
    left_head.append(Paragraph(f"Tel: {prop.get('contact_number', '')}", muted))

    right_head = [
        Paragraph("STAFF PAYMENT RECEIPT", ParagraphStyle("R", parent=navy_h, alignment=TA_RIGHT)),
        Paragraph("Wage Statement (Non-Tax Receipt)", ParagraphStyle("R2", parent=muted, alignment=TA_RIGHT)),
        Paragraph(f"<b>Receipt #: {receipt_data['receipt_number']}</b>", ParagraphStyle("R3", parent=body, alignment=TA_RIGHT)),
        Paragraph(f"Issue Date: {_fmt_date(receipt_data['issue_date'])}", ParagraphStyle("R4", parent=muted, alignment=TA_RIGHT)),
    ]

    ht = Table([[left_head, right_head]], colWidths=[95 * mm, 83 * mm])
    ht.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, 0), 1.5, NAVY), ("BOTTOMPADDING", (0, 0), (-1, 0), 8)]))
    elements.append(ht)
    elements.append(Spacer(1, 6 * mm))

    emp_box = Table(
        [
            [
                [
                    Paragraph("EMPLOYEE DETAILS", sec_lbl),
                    Paragraph(f"<b>{staff.get('full_name', '')}</b>", body),
                    Paragraph(f"Role: {str(staff.get('job_role', '')).replace('_', ' ').title()}", muted),
                    Paragraph(f"Phone: {staff.get('phone', '')}", muted),
                ],
                [
                    Paragraph("PAYMENT PERIOD & REFERENCE", sec_lbl),
                    Paragraph(f"<b>Payment Ref:</b> {pay.get('payment_reference', '')}", body),
                    Paragraph(f"<b>Period:</b> {pay.get('period_start', '')} to {pay.get('period_end', '')}", muted),
                    Paragraph(f"<b>Payment Date:</b> {pay.get('payment_date', '')} ({pay.get('payment_method', '')})", muted),
                ],
            ]
        ],
        colWidths=[89 * mm, 89 * mm],
    )
    emp_box.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BACKGROUND", (0, 0), (-1, -1), BG_LIGHT),
                ("BOX", (0, 0), (-1, -1), 0.5, SLATE_200),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(emp_box)
    elements.append(Spacer(1, 6 * mm))

    wage_rows = [
        ["Wage & Payment Breakdown", "Value / Amount"],
        ["Daily Wage Rate", _fmt_money(pay.get("daily_wage_snapshot", 0), sym)],
        ["Total Days Worked (Attendance Units)", f"{pay.get('days_worked', '0.00')} days"],
        ["Gross Salary Earned (Days × Daily Wage)", _fmt_money(pay.get("gross_salary", 0), sym)],
        ["Previous Outstanding Balance", _fmt_money(pay.get("previous_outstanding", 0), sym)],
        ["Advance Deducted", f"-{_fmt_money(pay.get('advance_deducted', 0), sym)}"],
        ["Additional Advance Paid", _fmt_money(pay.get("advance_paid", 0), sym)],
        ["Amount Paid Now", _fmt_money(pay.get("amount_paid", 0), sym)],
        ["Remaining Balance Payable", _fmt_money(pay.get("remaining_balance", 0), sym)],
    ]
    wt = Table(wage_rows, colWidths=[122 * mm, 56 * mm])
    wt.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, BG_LIGHT]),
                ("GRID", (0, 0), (-1, -1), 0.4, SLATE_200),
                ("FONTNAME", (0, 7), (-1, 7), "Helvetica-Bold"),
                ("TEXTCOLOR", (0, 7), (-1, 7), GREEN_TEXT),
                ("BACKGROUND", (0, 7), (-1, 7), GREEN_BG),
                ("FONTNAME", (0, 8), (-1, 8), "Helvetica-Bold"),
                ("TEXTCOLOR", (0, 8), (-1, 8), NAVY),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(wt)
    elements.append(Spacer(1, 8 * mm))

    if pay.get("transaction_reference") or pay.get("notes"):
        elements.append(Paragraph(f"<b>Transaction Ref:</b> {pay.get('transaction_reference') or 'N/A'}", muted))
        if pay.get("notes"):
            elements.append(Paragraph(f"<b>Notes:</b> {pay['notes']}", muted))
        elements.append(Spacer(1, 8 * mm))

    sigs = Table(
        [
            [
                Paragraph("____________________________<br/>Employer / Authorized Signature", ParagraphStyle("S1", parent=muted, alignment=TA_CENTER)),
                Paragraph("____________________________<br/>Employee Signature", ParagraphStyle("S2", parent=muted, alignment=TA_CENTER)),
            ]
        ],
        colWidths=[89 * mm, 89 * mm],
    )
    elements.append(sigs)
    doc.build(elements)
    return buffer.getvalue()


def generate_report_pdf(title: str, subtitle: str, columns: List[str], rows: List[List[str]]) -> bytes:
    """Render a generic clean A4 tabular PDF for Financial Reports export."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=title,
    )
    styles = getSampleStyleSheet()
    elements: List[Any] = [
        Paragraph(title, ParagraphStyle("RT", parent=styles["Heading1"], fontSize=16, textColor=NAVY)),
        Paragraph(subtitle, ParagraphStyle("RS", parent=styles["Normal"], fontSize=9, textColor=SLATE_500)),
        Spacer(1, 5 * mm),
    ]
    data = [columns] + rows
    col_w = (182 * mm) / max(1, len(columns))
    tbl = Table(data, colWidths=[col_w] * len(columns), repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, BG_LIGHT]),
                ("GRID", (0, 0), (-1, -1), 0.4, SLATE_200),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(tbl)
    doc.build(elements)
    return buffer.getvalue()
