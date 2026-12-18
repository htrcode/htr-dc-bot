"""USD/INR price parsing, formatting and discount math for quick-built plans."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from utils.embed_config import EmbedError

MAX_PRICE = Decimal("1000000")
MAX_DISCOUNT = Decimal("100")
HUNDRED = Decimal("100")
ONE = Decimal("1")


def _to_decimal(raw: object, field: str) -> Decimal:
    if isinstance(raw, Decimal):
        value = raw
    elif isinstance(raw, (int, float)) and not isinstance(raw, bool):
        value = Decimal(str(raw))
    elif isinstance(raw, str):
        text = raw.strip()
        for symbol in ("$", "₹", ",", "USD", "INR", "usd", "inr"):
            text = text.replace(symbol, "")
        text = text.strip()
        if not text:
            raise EmbedError(f"{field} is required. Enter a number such as 18 or 18.50.")
        try:
            value = Decimal(text)
        except InvalidOperation:
            raise EmbedError(f"{field} must be a number such as 18 or 18.50.") from None
    else:
        raise EmbedError(f"{field} must be a number such as 18 or 18.50.")
    if not value.is_finite():
        raise EmbedError(f"{field} must be a normal number.")
    return value


def parse_money_minor(raw: object, *, field: str) -> int:
    """Parse a price and return the smallest currency unit (cents or paise)."""
    value = _to_decimal(raw, field)
    if value < 0:
        raise EmbedError(f"{field} cannot be negative.")
    if value > MAX_PRICE:
        raise EmbedError(f"{field} is too large. The maximum is {MAX_PRICE:,}.")
    return int((value * HUNDRED).quantize(ONE, rounding=ROUND_HALF_UP))


def parse_discount(raw: object) -> Decimal:
    value = _to_decimal(raw, "Discount percent")
    if value < 0 or value > MAX_DISCOUNT:
        raise EmbedError("Discount percent must be between 0 and 100.")
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def normalize_percent(raw: object) -> str:
    value = parse_discount(raw)
    return format(value.normalize(), "f")


def _format_minor(amount_minor: int, symbol: str) -> str:
    whole, fraction = divmod(int(amount_minor), 100)
    text = f"{symbol}{whole:,}"
    if fraction:
        text += f".{fraction:02d}"
    return text


def format_usd_minor(cents: int) -> str:
    return _format_minor(cents, "$")


def format_inr_minor(paise: int) -> str:
    return _format_minor(paise, "₹")


def apply_discount_minor(amount_minor: int, percent: object) -> int:
    value = parse_discount(percent)
    factor = (HUNDRED - value) / HUNDRED
    return int((Decimal(int(amount_minor)) * factor).quantize(ONE, rounding=ROUND_HALF_UP))


def base_price_text(usd_cents: int, inr_paise: int) -> str:
    return f"{format_usd_minor(usd_cents)} USD / {format_inr_minor(inr_paise)} INR"


def plan_price_text(usd_cents: int, inr_paise: int, percent: object = 0) -> str:
    value = parse_discount(percent)
    base = base_price_text(usd_cents, inr_paise)
    if value == 0:
        return base
    discounted = base_price_text(
        apply_discount_minor(usd_cents, value),
        apply_discount_minor(inr_paise, value),
    )
    percent_text = normalize_percent(value)
    return f"{discounted} ({percent_text}% off; was {base})"


def format_minor_input(amount_minor: int) -> str:
    """Compact number for editing a quick-build machine line again."""
    whole, fraction = divmod(int(amount_minor), 100)
    if not fraction:
        return str(whole)
    return f"{whole}.{fraction:02d}".rstrip("0")
