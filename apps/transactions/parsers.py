"""Thai bank notification, SMS, and slip text/QR parser."""

from __future__ import annotations

import datetime
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from django.utils import timezone

from apps.transactions.models import CategoryType

# Official Bank of Thailand 3-digit bank codes used in Slip Mini-QR
BOT_BANK_CODE_MAP: dict[str, str] = {
    "002": "bbl",
    "004": "kbank",
    "006": "ktb",
    "011": "ttb",
    "014": "scb",
    "022": "cimb",
    "024": "uob",
    "025": "bay",
    "030": "gsb",
    "033": "ghb",
    "034": "baac",
    "066": "ibank",
    "067": "tisco",
    "069": "kkp",
    "070": "icbc",
    "071": "tcrb",
    "073": "lhb",
    "076": "ttb",
}

BANK_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("kbank", ("k plus", "kplus", "kbank", "kasikorn", "กสิกร", "ธ.กสิกร")),
    ("scb", ("scb", "scbeasy", "ไทยพาณิชย์", "ธ.ไทยพาณิชย์")),
    ("ktb", ("krungthai", "ktb", "กรุงไทย", "เป๋าตัง")),
    ("bbl", ("bangkok bank", "bualuang", "bbl", "กรุงเทพ", "บัวหลวง")),
    ("bay", ("krungsri", "kma", "bay", "กรุงศรี")),
    ("ttb", ("ttb", "tmb", "ทีทีบี", "ทหารไทย")),
    ("gsb", ("mymo", "gsb", "ออมสิน")),
    ("baac", ("baac", "ธ.ก.ส.", "ธกส")),
    ("ghb", ("ghb", "gh bank", "ธอส", "อาคารสงเคราะห์")),
    ("kkp", ("kkp", "kiatnakin", "เกียรตินาคิน")),
    ("uob", ("uob", "ยูโอบี")),
    ("cimb", ("cimb", "ซีไอเอ็มบี")),
    ("lhb", ("lh bank", "lhb", "แลนด์ แอนด์ เฮ้าส์")),
    ("tisco", ("tisco", "ทิสโก้")),
    ("ibank", ("ibank", "อิสลามแห่งประเทศไทย")),
    ("icbc", ("icbc", "ไอซีบีซี")),
    ("tcrb", ("tcrb", "thai credit", "ไทยเครดิต")),
)

INCOME_KEYWORDS: tuple[str, ...] = (
    "เงินเข้า",
    "รับโอน",
    "โอนเงินเข้า",
    "ได้รับเงิน",
    "ฝากเงิน",
    "คืนเงิน",
    "เงินเดือนเข้า",
    "credited",
    "received",
    "deposit",
    "transfer in",
    "cashback",
)

EXPENSE_KEYWORDS: tuple[str, ...] = (
    "เงินออก",
    "โอนเงินออก",
    "โอนออก",
    "โอนเงินสำเร็จ",
    "โอนสำเร็จ",
    "โอนเงิน",
    "จ่ายเงิน",
    "จ่ายบิล",
    "ชำระเงิน",
    "ชำระค่า",
    "ถอนเงิน",
    "หักบัญชี",
    "ใช้จ่าย",
    "เติมเงิน",
    "ซื้อสินค้า",
    "withdrawn",
    "withdrawal",
    "paid",
    "payment",
    "transfer out",
    "debit",
    "purchase",
)

SLIP_INDICATORS: tuple[str, ...] = (
    "โอนเงินสำเร็จ",
    "ชำระเงินสำเร็จ",
    "จ่ายบิลสำเร็จ",
    "เติมเงินสำเร็จ",
    "รหัสอ้างอิง",
    "เลขที่รายการ",
    "เลขที่อ้างอิง",
    "ค่าธรรมเนียม",
    "จาก",
    "ไปยัง",
)

IGNORE_ONLY_KEYWORDS: tuple[str, ...] = (
    "otp",
    "รหัสยืนยัน",
    "รหัสผ่านชั่วคราว",
    "เข้าสู่ระบบ",
    "ล็อกอิน",
    "โปรโมชั่น",
    "สิทธิพิเศษ",
)

CATEGORY_HINT_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("เครื่องดื่ม", ("cafe", "coffee", "amazon", "starbucks", "กาแฟ", "ชาไข่มุก", "all cafe")),
    (
        "อาหาร",
        (
            "7-eleven",
            "7-11",
            "cp all",
            "grabfood",
            "lineman",
            "robinhood",
            "foodpanda",
            "mk ",
            "kfc",
            "mcdonald",
            "ข้าว",
            "อาหาร",
            "ก๋วยเตี๋ยว",
            "สุกี้",
        ),
    ),
    (
        "เดินทาง",
        ("grab", "bolt", "bts", "mrt", "ptt", "บางจาก", "shell", "caltex", "ทางด่วน", "น้ำมัน"),
    ),
    ("น้ำ/ไฟ", ("การไฟฟ้า", "การประปา", "pea", "mea", "pwa", "ค่าไฟ", "ค่าน้ำ")),
    ("มือถือ/เน็ต", ("ais", "true", "dtac", "3bb", "nt ", "ค่าเน็ต", "เติมเงินมือถือ")),
    ("ช้อปปิ้ง", ("shopee", "lazada", "tiktok shop", "lotus", "big c", "tops", "makro")),
    ("สุขภาพ", ("โรงพยาบาล", "คลินิก", "ร้านยา", "boots", "watsons", "hospital")),
    ("เงินเดือน", ("เงินเดือน", "salary", "payroll")),
)

# Matches numbers formatted as currency amounts (e.g. 120.00, 1,250.50, 500)
_AMOUNT_WITH_UNIT_RE = re.compile(
    r"(?:(?:THB|฿)\s*([\d,]+(?:\.\d{1,2})?)|([\d,]+(?:\.\d{1,2})?)\s*(?:บาท|บ\.|THB|฿))",
    re.IGNORECASE,
)
_LABELED_AMOUNT_RE = re.compile(
    r"(?:จำนวน(?:เงิน)?|ยอดเงิน|ยอดโอน|ยอดชำระ|amount)\s*[:：]?\s*(?:THB|฿)?\s*([\d,]+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)
_DECIMAL_AMOUNT_RE = re.compile(r"(?<![\d\-/])([\d,]+\.\d{2})(?!\d)")
_REF_RE = re.compile(
    r"(?:รหัสอ้างอิง|เลขที่รายการ|เลขที่อ้างอิง|ref(?:erence)?\.?\s*(?:no\.?)?)\s*[:：]?\s*([A-Za-z0-9\-_]{6,40})",
    re.IGNORECASE,
)
_BALANCE_LINE_RE = re.compile(
    r"(?:ยอดคงเหลือ|คงเหลือ|ยอดเงินคงเหลือ|ค่าธรรมเนียม|balance|avail(?:able)?|fee)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ParsedNotification:
    tx_type: str  # CategoryType.INCOME | CategoryType.EXPENSE
    amount: Decimal
    bank_code: str  # e.g. "kbank", "scb", "" if unknown
    note: str
    ref: str
    category_hint: str
    occurred_date: datetime.date


def parse_thai_slip_qr(qr_payload: str) -> dict[str, str]:
    """Parse BOT Thai Bank Slip Mini-QR (EMVCo TLV format) for bank code and ref."""
    raw = (qr_payload or "").strip()
    if len(raw) < 16:
        return {}

    def _parse_tlv(s: str) -> dict[str, str]:
        out: dict[str, str] = {}
        idx = 0
        n = len(s)
        while idx + 4 <= n:
            tag = s[idx : idx + 2]
            length_str = s[idx + 2 : idx + 4]
            if not length_str.isdigit():
                break
            length = int(length_str)
            val_start = idx + 4
            val_end = val_start + length
            if val_end > n:
                break
            out[tag] = s[val_start:val_end]
            idx = val_end
        return out

    top = _parse_tlv(raw)
    tag00 = top.get("00", "")
    if not tag00:
        return {}

    sub = _parse_tlv(tag00)
    if sub.get("00") != "000001":
        return {}

    bot_code = sub.get("01", "").strip()
    trans_ref = sub.get("02", "").strip()
    bank_code = BOT_BANK_CODE_MAP.get(bot_code, "")
    return {
        "bot_code": bot_code,
        "bank_code": bank_code,
        "ref": trans_ref[:100],
    }


def _detect_bank_code(combined_lower: str, source_lower: str, qr_bank: str) -> str:
    if qr_bank:
        return qr_bank
    for code, _ in BANK_KEYWORDS:
        if source_lower == code or source_lower == f"bank:{code}":
            return code
    for code, keywords in BANK_KEYWORDS:
        if any(kw in combined_lower for kw in keywords):
            return code
    return ""


def _parse_decimal(raw_num: str) -> Decimal | None:
    cleaned = raw_num.replace(",", "").strip()
    try:
        val = Decimal(cleaned).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None
    if val <= Decimal("0.00") or val > Decimal("999999999.99"):
        return None
    return val


def _extract_amount(text: str) -> Decimal | None:
    # Remove balance / fee lines first so we never capture remaining balance or 0.00 fee
    filtered_lines = []
    for line in text.splitlines():
        if _BALANCE_LINE_RE.search(line):
            # If the same line ALSO has a transaction verb before "คงเหลือ", keep only the prefix
            split_match = _BALANCE_LINE_RE.search(line)
            if split_match and split_match.start() > 0:
                filtered_lines.append(line[: split_match.start()])
            continue
        filtered_lines.append(line)
    cleaned_text = "\n".join(filtered_lines).strip() or text

    # 1. Explicit labeled amount ("จำนวน: 120.00")
    m_label = _LABELED_AMOUNT_RE.search(cleaned_text)
    if m_label:
        val = _parse_decimal(m_label.group(1))
        if val is not None:
            return val

    # 2. Amount with THB / บาท / บ. / ฿
    for match in _AMOUNT_WITH_UNIT_RE.finditer(cleaned_text):
        num_str = match.group(1) or match.group(2)
        if num_str:
            val = _parse_decimal(num_str)
            if val is not None:
                return val

    # 3. Fallback: first 2-decimal number (e.g. 120.00)
    for match in _DECIMAL_AMOUNT_RE.finditer(cleaned_text):
        val = _parse_decimal(match.group(1))
        if val is not None:
            return val

    return None


def _detect_tx_type(combined_lower: str, is_slip: bool) -> str | None:
    has_income = any(kw in combined_lower for kw in INCOME_KEYWORDS)
    has_expense = any(kw in combined_lower for kw in EXPENSE_KEYWORDS)

    if has_income and not has_expense:
        return CategoryType.INCOME
    if has_expense and not has_income:
        return CategoryType.EXPENSE
    if has_income and has_expense:
        # Compare earliest match position
        inc_pos = min(
            (combined_lower.find(kw) for kw in INCOME_KEYWORDS if kw in combined_lower),
            default=999999,
        )
        exp_pos = min(
            (combined_lower.find(kw) for kw in EXPENSE_KEYWORDS if kw in combined_lower),
            default=999999,
        )
        return CategoryType.INCOME if inc_pos < exp_pos else CategoryType.EXPENSE

    # On bank transfer slips, default to EXPENSE if slip indicators are present
    if is_slip or any(kw in combined_lower for kw in SLIP_INDICATORS):
        return CategoryType.EXPENSE

    return None


def _detect_category_hint(combined_lower: str) -> str:
    for cat_name, keywords in CATEGORY_HINT_RULES:
        if any(kw in combined_lower for kw in keywords):
            return cat_name
    return ""


def _build_note(text: str, title: str, tx_type: str, is_slip: bool) -> str:
    # Try to extract recipient / merchant line if present on slips
    recipient_match = re.search(
        r"(?:ไปยัง|ผู้รับเงิน|ร้านค้า|to|merchant)\s*[:：]?\s*([^\n\r]{2,60})",
        text,
        re.IGNORECASE,
    )
    if recipient_match:
        candidate = " ".join(recipient_match.group(1).split())
        if candidate and not candidate.replace("-", "").replace("x", "").isdigit():
            return candidate[:120]

    first_line = ""
    for line in text.splitlines():
        stripped = " ".join(line.split())
        if stripped and not _BALANCE_LINE_RE.search(stripped):
            first_line = stripped
            break

    if title and title.strip():
        summary = f"{title.strip()}: {first_line}" if first_line else title.strip()
    elif first_line:
        summary = first_line
    elif is_slip:
        summary = "สลิปโอนเงิน"
    else:
        summary = "รับโอนอัตโนมัติ" if tx_type == CategoryType.INCOME else "รายจ่ายอัตโนมัติ"

    return summary[:160]


def parse_thai_notification(
    text: str,
    *,
    title: str = "",
    source: str = "",
    qr_payload: str = "",
    is_slip: bool = False,
) -> ParsedNotification | None:
    """Parse Thai bank SMS, push notification, or slip OCR text into structured fields."""
    raw_text = (text or "").strip()
    raw_title = (title or "").strip()
    if not raw_text and not raw_title:
        return None

    combined = f"{raw_title}\n{raw_text}".strip()
    combined_lower = combined.lower()
    source_lower = (source or "").strip().lower()

    qr_info = parse_thai_slip_qr(qr_payload) if qr_payload else {}
    tx_type = _detect_tx_type(combined_lower, is_slip=is_slip or bool(qr_info))

    # Ignore non-transaction OTP / promo notifications
    if tx_type is None:
        return None
    if any(kw in combined_lower for kw in IGNORE_ONLY_KEYWORDS) and not (
        is_slip or qr_info or _AMOUNT_WITH_UNIT_RE.search(combined)
    ):
        return None

    amount = _extract_amount(combined)
    if amount is None:
        return None

    bank_code = _detect_bank_code(combined_lower, source_lower, qr_info.get("bank_code", ""))

    ref = qr_info.get("ref", "")
    if not ref:
        ref_match = _REF_RE.search(combined)
        if ref_match:
            ref = ref_match.group(1).strip()[:100]

    note = _build_note(raw_text, raw_title, tx_type, is_slip=is_slip or bool(qr_info))
    category_hint = _detect_category_hint(combined_lower)

    return ParsedNotification(
        tx_type=tx_type,
        amount=amount,
        bank_code=bank_code,
        note=note,
        ref=ref,
        category_hint=category_hint,
        occurred_date=timezone.localdate(),
    )
