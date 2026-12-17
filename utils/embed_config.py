"""Constants, validation and custom IDs for the /embed menu builder."""
from __future__ import annotations

import re
from urllib.parse import urlparse

LIMITS = {
    "EMBED_NAME": 50,
    "EMBED_TITLE": 256,
    "EMBED_DESCRIPTION": 4000,
    "EMBED_FOOTER": 1500,
    "EMBED_TOTAL": 6000,
    "URL": 2048,
    "BUTTON_LABEL": 80,
    "BUTTON_EMOJI": 64,
    "BACK_LABEL": 80,
    "LEVEL_TITLE": 256,
    "LEVEL_DESCRIPTION": 3500,
    "LEVEL_FOOTER": 1000,
    "PLAN_NAME": 80,
    "PLAN_PRICE": 80,
    "PLAN_RAM": 80,
    "PLAN_CPU": 150,
    "PLAN_STORAGE": 150,
    "PLAN_DDOS": 200,
    "PLAN_LOCATION": 150,
    "PLAN_FEATURES": 800,
    "PLAN_DESCRIPTION": 1500,
    "MAX_MAIN_BUTTONS": 25,
    "MAX_OPTIONS_PER_BUTTON": 24,
    "MAX_PLANS_PER_OPTION": 24,
    "BUTTONS_PER_ROW": 5,
    "COMPONENT_ID": 100,
}

COLOR_NAMES = {
    # Core Discord colors and existing aliases
    "blurple": 0x5865F2,
    "brand": 0x5865F2,
    "blue": 0x3498DB,
    "navy": 0x34495E,
    "green": 0x2ECC71,
    "darkgreen": 0x1E8449,
    "red": 0xE74C3C,
    "darkred": 0x992D22,
    "yellow": 0xF1C40F,
    "gold": 0xF5B041,
    "orange": 0xE67E22,
    "purple": 0x9B59B6,
    "darkpurple": 0x71368A,
    "pink": 0xEB459E,
    "teal": 0x1ABC9C,
    "aqua": 0x1ABC9C,
    "gray": 0x95A5A6,
    "grey": 0x95A5A6,
    "darkgray": 0x2C3E50,
    "darkgrey": 0x2C3E50,
    "black": 0x000000,
    "white": 0xFFFFFF,
    # Premium palette
    "midnight": 0x0B1020,
    "obsidian": 0x111827,
    "charcoal": 0x1F2937,
    "slate": 0x334155,
    "steel": 0x64748B,
    "silver": 0xC0C0C0,
    "platinum": 0xE5E4E2,
    "royalblue": 0x2563EB,
    "sapphire": 0x0F52BA,
    "cobalt": 0x0047AB,
    "ocean": 0x0EA5E9,
    "sky": 0x38BDF8,
    "cyan": 0x06B6D4,
    "ice": 0xA5F3FC,
    "turquoise": 0x40E0D0,
    "mint": 0x34D399,
    "jade": 0x00A86B,
    "emerald": 0x10B981,
    "forest": 0x166534,
    "lime": 0x84CC16,
    "olive": 0x808000,
    "amber": 0xF59E0B,
    "sunset": 0xFF7A18,
    "coral": 0xFF6B6B,
    "peach": 0xFFB07C,
    "bronze": 0xB87333,
    "copper": 0xC27C3E,
    "rosegold": 0xB76E79,
    "crimson": 0xDC143C,
    "ruby": 0xE0115F,
    "burgundy": 0x800020,
    "wine": 0x722F37,
    "maroon": 0x800000,
    "scarlet": 0xFF2400,
    "amethyst": 0x9966CC,
    "violet": 0x8B5CF6,
    "royalpurple": 0x7851A9,
    "indigo": 0x4F46E5,
    "lavender": 0xB497FF,
    "magenta": 0xD946EF,
    "fuchsia": 0xFF00FF,
    "neonpink": 0xFF4DA6,
    "hotpink": 0xFF69B4,
    "rose": 0xF43F5E,
    "blush": 0xFF8FA3,
    "neonblue": 0x00E5FF,
    "neongreen": 0x39FF14,
}

BUTTON_STYLE_VALUES = {"primary": 1, "secondary": 2, "success": 3, "danger": 4}
BUTTON_STYLE_ALIASES = {
    "blurple": 1,
    "blue": 1,
    "indigo": 1,
    "gray": 2,
    "grey": 2,
    "green": 3,
    "red": 4,
}
BUTTON_STYLE_NAMES = {1: "Primary", 2: "Secondary", 3: "Success", 4: "Danger"}

DEFAULTS = {
    "COLOR": 0x5865F2,
    "MAIN_STYLE": 1,
    "OPTION_STYLE": 1,
    "PLAN_STYLE": 3,
    "BACK_LABEL": "Back",
}

PLAN_FIELD_NAMES = {
    "price": "💰 Monthly price",
    "ram": "🧠 RAM",
    "cpu": "⚙️ CPU",
    "storage": "💾 Storage",
    "ddos": "🛡️ DDoS protection",
    "location": "🌍 Server location",
    "features": "✨ Additional features",
    "ticket": "🎫 Ticket channel",
    "selected_by": "👤 Selected by",
}

PREVIEW_NOTICE = "Preview mode — only you can see this. Nothing is sent to ticket channels."
MENU_UNAVAILABLE = "This menu is no longer available. An administrator may have changed or removed it."

STYLE_CHOICES = [
    ("Blurple (Primary)", "Primary"),
    ("Gray (Secondary)", "Secondary"),
    ("Green (Success)", "Success"),
    ("Red (Danger)", "Danger"),
]


class EmbedError(Exception):
    """A problem the administrator or menu user can fix; safe to show as text."""


def to_multiline(raw: str) -> str:
    return (
        str(raw)
        .replace("\\r\\n", "\n")
        .replace("\\n", "\n")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .strip()
    )


def is_clear_value(raw: object) -> bool:
    return isinstance(raw, str) and raw.strip().lower() == "none"


def parse_positive_id(raw: object, field: str = "ID") -> int:
    text = str(raw or "").strip()
    if not re.fullmatch(r"[1-9]\d*", text):
        raise EmbedError(f"{field} must be a positive numeric ID.")
    return int(text)


def try_parse_positive_id(raw: object) -> int | None:
    try:
        return parse_positive_id(raw)
    except EmbedError:
        return None


def normalize_embed_name(raw: object) -> str:
    if not isinstance(raw, str):
        raise EmbedError("Embed name is required.")
    name = raw.strip().lower()
    if not name:
        raise EmbedError("Embed name is required.")
    if len(name) > LIMITS["EMBED_NAME"]:
        raise EmbedError(f"Embed name must be {LIMITS['EMBED_NAME']} characters or fewer.")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", name):
        raise EmbedError(
            "Embed name may use only lowercase letters, numbers, hyphens and underscores. "
            "It must start with a letter or number."
        )
    return name


def clean_text(raw: object, *, field: str = "Value", min_len: int = 1, max_len: int = 256,
               multiline: bool = False) -> str:
    if not isinstance(raw, str):
        raise EmbedError(f"{field} is required.")
    value = to_multiline(raw) if multiline else re.sub(r"\s+", " ", raw).strip()
    if len(value) < min_len:
        raise EmbedError(f"{field} is required.")
    if max_len and len(value) > max_len:
        raise EmbedError(f"{field} must be {max_len} characters or fewer.")
    return value


def normalize_line(raw: object, *, field: str = "Value", min_len: int = 1, max_len: int = 256) -> str:
    return clean_text(raw, field=field, min_len=min_len, max_len=max_len, multiline=False)


def normalize_paragraph(raw: object, *, field: str = "Description", max_len: int = 3500) -> str:
    return clean_text(raw, field=field, min_len=1, max_len=max_len, multiline=True)


def normalize_optional_line(raw: object, *, field: str = "Value", max_len: int = 256) -> str | None:
    if raw is None or is_clear_value(raw):
        return None
    return clean_text(raw, field=field, min_len=1, max_len=max_len, multiline=False)


def normalize_optional_paragraph(raw: object, *, field: str = "Description", max_len: int = 1500) -> str | None:
    if raw is None or is_clear_value(raw):
        return None
    return clean_text(raw, field=field, min_len=1, max_len=max_len, multiline=True)


def parse_color(raw: object, *, field: str = "Color") -> int:
    if isinstance(raw, int) and not isinstance(raw, bool) and 0 <= raw <= 0xFFFFFF:
        return raw
    if not isinstance(raw, str):
        raise EmbedError(f"{field} must be a hex code like #5865F2 or a color name like blurple.")
    text = raw.strip().lower()
    if text in COLOR_NAMES:
        return COLOR_NAMES[text]
    hex_value = text[1:] if text.startswith("#") else text
    if re.fullmatch(r"[0-9a-f]{3}", hex_value):
        hex_value = "".join(ch * 2 for ch in hex_value)
    if re.fullmatch(r"[0-9a-f]{6}", hex_value):
        return int(hex_value, 16)
    raise EmbedError(
        f"{field} must be a hex code like #5865F2 or a named color such as midnight, "
        "sapphire, emerald, gold, crimson, violet, rose or platinum. "
        "Pick a name from autocomplete, or enter any 6-digit hex code."
    )


def parse_color_or_null(raw: object, *, field: str = "Color") -> int | None:
    if raw is None or is_clear_value(raw):
        return None
    return parse_color(raw, field=field)


def normalize_url(raw: object, *, field: str = "URL") -> str:
    if not isinstance(raw, str):
        raise EmbedError(f"{field} must be a URL.")
    value = raw.strip()
    if not value:
        raise EmbedError(f"{field} must be a URL.")
    if len(value) > LIMITS["URL"]:
        raise EmbedError(f"{field} must be {LIMITS['URL']} characters or fewer.")
    if re.search(r"\s", value):
        raise EmbedError(f"{field} must not contain spaces.")
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise EmbedError(f"{field} must be a full URL starting with https:// or http://.")
    return value


def normalize_url_or_null(raw: object, *, field: str = "URL") -> str | None:
    if raw is None or is_clear_value(raw):
        return None
    return normalize_url(raw, field=field)


_CUSTOM_EMOJI = re.compile(r"^<(a?):([A-Za-z0-9_]{2,32}):(\d{5,25})>$")


def _is_emoji_signal(value: str) -> bool:
    for ch in value:
        code = ord(ch)
        if (
            0x1F000 <= code <= 0x1FAFF
            or 0x2600 <= code <= 0x27BF
            or 0x2190 <= code <= 0x21FF
            or 0x2B00 <= code <= 0x2BFF
            or 0x2300 <= code <= 0x23FF
            or 0x1F1E6 <= code <= 0x1F1FF
            or code in (0xFE0F, 0xFE0E, 0x200D, 0x20E3)
        ):
            return True
    return False


def normalize_emoji(raw: object, *, field: str = "Emoji") -> str:
    if not isinstance(raw, str):
        raise EmbedError(f"{field} must be an emoji.")
    value = raw.strip()
    if not value:
        raise EmbedError(f"{field} must be an emoji.")
    if _CUSTOM_EMOJI.fullmatch(value):
        return value
    if len(value) > 8 or re.search(r"\s", value) or not _is_emoji_signal(value):
        raise EmbedError(f"{field} must be one Unicode emoji or a custom emoji like <:name:id>.")
    return value


def normalize_emoji_or_null(raw: object, *, field: str = "Emoji") -> str | None:
    if raw is None or is_clear_value(raw):
        return None
    return normalize_emoji(raw, field=field)


def parse_button_style(raw: object, *, field: str = "Button style") -> int:
    if isinstance(raw, int) and not isinstance(raw, bool) and raw in BUTTON_STYLE_NAMES:
        return raw
    if isinstance(raw, str):
        key = raw.strip().lower()
        if key in BUTTON_STYLE_VALUES:
            return BUTTON_STYLE_VALUES[key]
        if key in BUTTON_STYLE_ALIASES:
            return BUTTON_STYLE_ALIASES[key]
    raise EmbedError(
        f"{field} must be Blurple (Primary), Gray (Secondary), Green (Success) or Red (Danger). "
        "Discord allows these four button colors."
    )


def assert_embed_total(title: str = "", description: str = "", footer: str = "",
                       fields: list[tuple[str, str]] | None = None, *, label: str = "Embed") -> None:
    total = len(title or "") + len(description or "") + len(footer or "")
    for name, value in fields or []:
        total += len(name or "") + len(value or "")
    if total > LIMITS["EMBED_TOTAL"]:
        raise EmbedError(
            f"{label} is too long: Discord allows {LIMITS['EMBED_TOTAL']} characters across the "
            f"title, description, footer and fields. Shorten it by at least "
            f"{total - LIMITS['EMBED_TOTAL']} characters."
        )


_EXISTING_BULLET = re.compile(r"^([•\-*]|\d+[.)]|✅|✔|🔹|▫)", re.UNICODE)


def format_features(raw: str | None) -> str:
    if not raw:
        return ""
    lines = []
    for line in raw.split("\n"):
        line = line.strip()
        if not line:
            continue
        lines.append(line if _EXISTING_BULLET.match(line) else f"• {line}")
    return "\n".join(lines)


# ------------------------------------------------------------------ custom IDs
# Format: es:<level>:<mode>:<embedId>:<buttonId>[:<optionId>][:<planId>|:back]
# mode L = live menu, P = private administrator preview.

def _build_id(parts: list[object]) -> str:
    custom_id = ":".join(str(p) for p in parts)
    if len(custom_id) > LIMITS["COMPONENT_ID"]:
        raise EmbedError("The generated button ID is too long for Discord.")
    return custom_id


def main_button_id(mode: str, embed_id: int, button_id: int) -> str:
    return _build_id(["es", 1, mode, embed_id, button_id])


def option_button_id(mode: str, embed_id: int, button_id: int, option_id: int) -> str:
    return _build_id(["es", 2, mode, embed_id, button_id, option_id])


def back_from_level2_id(mode: str, embed_id: int, button_id: int) -> str:
    return _build_id(["es", 2, mode, embed_id, button_id, "back"])


def plan_button_id(mode: str, embed_id: int, button_id: int, option_id: int, plan_id: int) -> str:
    return _build_id(["es", 3, mode, embed_id, button_id, option_id, plan_id])


def back_from_level3_id(mode: str, embed_id: int, button_id: int, option_id: int) -> str:
    return _build_id(["es", 3, mode, embed_id, button_id, option_id, "back"])


def back_from_level4_id(mode: str, embed_id: int, button_id: int, option_id: int) -> str:
    return _build_id(["es", 4, mode, embed_id, button_id, option_id, "back"])


def parse_custom_id(custom_id: str) -> dict | None:
    if not isinstance(custom_id, str) or not custom_id.startswith("es:"):
        return None
    parts = custom_id.split(":")
    if len(parts) < 5 or parts[0] != "es":
        return None
    if parts[1] not in ("1", "2", "3", "4") or parts[2] not in ("L", "P"):
        return None
    level = int(parts[1])
    mode = parts[2]
    tail = parts[3:]

    def ids(values: list[str]) -> list[int] | None:
        out = []
        for value in values:
            if not re.fullmatch(r"[1-9]\d*", value):
                return None
            out.append(int(value))
        return out

    if level == 1:
        if len(tail) != 2:
            return None
        parsed = ids(tail)
        if parsed is None:
            return None
        return {"type": "main", "level": 1, "mode": mode, "embed_id": parsed[0], "button_id": parsed[1]}

    if level == 2:
        if len(tail) != 3:
            return None
        is_back = tail[2] == "back"
        parsed = ids(tail[:2] if is_back else tail)
        if parsed is None:
            return None
        base = {"level": 2, "mode": mode, "embed_id": parsed[0], "button_id": parsed[1]}
        if is_back:
            return {"type": "backToLevel1", **base}
        return {"type": "option", **base, "option_id": parsed[2]}

    if level == 3:
        if len(tail) != 4:
            return None
        is_back = tail[3] == "back"
        parsed = ids(tail[:3] if is_back else tail)
        if parsed is None:
            return None
        base = {
            "level": 3,
            "mode": mode,
            "embed_id": parsed[0],
            "button_id": parsed[1],
            "option_id": parsed[2],
        }
        if is_back:
            return {"type": "backToLevel2", **base}
        return {"type": "plan", **base, "plan_id": parsed[3]}

    if len(tail) != 4 or tail[3] != "back":
        return None
    parsed = ids(tail[:3])
    if parsed is None:
        return None
    return {
        "type": "backToLevel3",
        "level": 4,
        "mode": mode,
        "embed_id": parsed[0],
        "button_id": parsed[1],
        "option_id": parsed[2],
    }
