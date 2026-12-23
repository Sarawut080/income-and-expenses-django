"""Shared icon registries for Thai banks, wallets, and categories (zero emojis)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ThaiBankIcon:
    code: str
    label: str
    full_name: str
    bg: str
    fg: str = "#FFFFFF"

    @property
    def value(self) -> str:
        return f"bank:{self.code}"

    @property
    def svg_path(self) -> str:
        return f"icons/banks/{self.code}.svg"


THAI_BANK_LIST: tuple[ThaiBankIcon, ...] = (
    ThaiBankIcon("kbank", "กสิกรไทย", "ธนาคารกสิกรไทย (KBANK)", "#138F2D"),
    ThaiBankIcon("scb", "ไทยพาณิชย์", "ธนาคารไทยพาณิชย์ (SCB)", "#4E2E7F"),
    ThaiBankIcon("bbl", "กรุงเทพ", "ธนาคารกรุงเทพ (BBL)", "#1E4598"),
    ThaiBankIcon("ktb", "กรุงไทย", "ธนาคารกรุงไทย (KTB)", "#1BA5E1"),
    ThaiBankIcon("bay", "กรุงศรี", "ธนาคารกรุงศรีอยุธยา (BAY)", "#FEC43B", "#4B3200"),
    ThaiBankIcon("ttb", "ทีทีบี", "ธนาคารทหารไทยธนชาต (TTB)", "#0050F0"),
    ThaiBankIcon("gsb", "ออมสิน", "ธนาคารออมสิน (GSB)", "#EB198D"),
    ThaiBankIcon("baac", "ธ.ก.ส.", "ธนาคารเพื่อการเกษตรและสหกรณ์การเกษตร (BAAC)", "#4B9B1D"),
    ThaiBankIcon("ghb", "ธอส.", "ธนาคารอาคารสงเคราะห์ (GHB)", "#F57D23"),
    ThaiBankIcon("kkp", "เกียรตินาคินภัทร", "ธนาคารเกียรตินาคินภัทร (KKP)", "#594F9A"),
    ThaiBankIcon("uob", "ยูโอบี", "ธนาคารยูโอบี (UOB)", "#0B3979"),
    ThaiBankIcon("cimb", "ซีไอเอ็มบี", "ธนาคารซีไอเอ็มบี ไทย (CIMB)", "#7E2F36"),
    ThaiBankIcon("lhb", "LH Bank", "ธนาคารแลนด์ แอนด์ เฮ้าส์ (LHB)", "#6D6E71"),
    ThaiBankIcon("tisco", "ทิสโก้", "ธนาคารทิสโก้ (TISCO)", "#12549F"),
    ThaiBankIcon("ibank", "อิสลามฯ", "ธนาคารอิสลามแห่งประเทศไทย (iBank)", "#184615"),
    ThaiBankIcon("icbc", "ไอซีบีซี", "ธนาคารไอซีบีซี (ไทย) (ICBC)", "#C50F1C"),
    ThaiBankIcon("tcrb", "ไทยเครดิต", "ธนาคารไทยเครดิต (TCRB)", "#0A4AB3"),
)

THAI_BANKS_BY_CODE: dict[str, ThaiBankIcon] = {bank.code: bank for bank in THAI_BANK_LIST}

WALLET_LUCIDE_ICONS: tuple[tuple[str, str], ...] = (
    ("wallet", "กระเป๋าเงิน"),
    ("banknote", "เงินสด"),
    ("landmark", "ธนาคาร"),
    ("credit-card", "บัตรเครดิต"),
    ("piggy-bank", "ออมเงิน"),
    ("coins", "เหรียญ"),
    ("trending-up", "ลงทุน"),
    ("smartphone", "วอลเล็ต"),
)

LUCIDE_ICON_CHOICES: tuple[tuple[str, str], ...] = (
    ("utensils", "อาหาร"),
    ("coffee", "เครื่องดื่ม"),
    ("car", "เดินทาง"),
    ("home", "ที่อยู่อาศัย"),
    ("zap", "น้ำ/ไฟ"),
    ("shopping-bag", "ช้อปปิ้ง"),
    ("heart-pulse", "สุขภาพ"),
    ("smartphone", "มือถือ/เน็ต"),
    ("book-open", "การศึกษา"),
    ("gamepad-2", "บันเทิง"),
    ("plane", "ท่องเที่ยว"),
    ("gift", "ของขวัญ"),
    ("banknote", "เงินสด"),
    ("briefcase", "งาน/เงินเดือน"),
    ("landmark", "ธนาคาร"),
    ("credit-card", "บัตรเครดิต"),
    ("piggy-bank", "ออมเงิน"),
    ("wallet", "กระเป๋าเงิน"),
    ("trending-up", "ลงทุน"),
    ("coins", "เหรียญ/อื่นๆ"),
)

VALID_WALLET_ICON_VALUES: frozenset[str] = frozenset(
    {bank.value for bank in THAI_BANK_LIST} | {name for name, _ in WALLET_LUCIDE_ICONS}
)
VALID_LUCIDE_ICON_NAMES: frozenset[str] = frozenset(
    {name for name, _ in LUCIDE_ICON_CHOICES}
)


def resolve_wallet_icon(icon_value: str | None) -> dict:
    """Resolve a Wallet.icon string into either a Thai bank SVG badge or a Lucide icon."""
    raw = (icon_value or "wallet").strip()
    if raw.startswith("bank:"):
        code = raw.split(":", 1)[1].lower()
        bank = THAI_BANKS_BY_CODE.get(code)
        if bank:
            return {
                "is_bank": True,
                "value": bank.value,
                "code": bank.code,
                "label": bank.label,
                "full_name": bank.full_name,
                "bg": bank.bg,
                "fg": bank.fg,
                "svg_path": bank.svg_path,
                "lucide_name": "landmark",
            }
    lucide_name = raw if raw in VALID_LUCIDE_ICON_NAMES else "wallet"
    return {
        "is_bank": False,
        "value": lucide_name,
        "code": "",
        "label": lucide_name,
        "full_name": lucide_name,
        "bg": "",
        "fg": "",
        "svg_path": "",
        "lucide_name": lucide_name,
    }
