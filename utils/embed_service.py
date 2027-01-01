"""CRUD and validation for configurable /embed menus, stored in data/store.json."""
from __future__ import annotations

import copy
import datetime as dt

from utils import storage
from utils.embed_pricing import base_price_text, normalize_percent, parse_discount, plan_price_text
from utils.embed_config import (
    DEFAULTS,
    LIMITS,
    MENU_UNAVAILABLE,
    PLAN_FIELD_NAMES,
    EmbedError,
    assert_embed_total,
    format_features,
    is_clear_value,
    normalize_embed_name,
    normalize_emoji_or_null,
    normalize_line,
    normalize_optional_line,
    normalize_optional_paragraph,
    normalize_paragraph,
    normalize_url_or_null,
    parse_button_style,
    parse_color,
    parse_color_or_null,
    parse_positive_id,
    try_parse_positive_id,
)


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _find_embed_by_id(guild_data: dict, embed_id: object) -> dict | None:
    wanted = try_parse_positive_id(embed_id)
    if wanted is None:
        return None
    for embed in guild_data.get("embeds", {}).values():
        if embed.get("id") == wanted:
            return embed
    return None


def _require_embed_for_update(guild_data: dict, embed_id: object) -> dict:
    embed = _find_embed_by_id(guild_data, embed_id)
    if embed is None:
        raise EmbedError("That embed no longer exists.")
    return embed


def _find_button(embed: dict, button_id: object) -> dict | None:
    wanted = try_parse_positive_id(button_id)
    if wanted is None:
        return None
    return next((b for b in embed.get("buttons", []) if b.get("id") == wanted), None)


def _require_button(embed: dict, button_id: object) -> dict:
    button = _find_button(embed, button_id)
    if button is None:
        raise EmbedError(
            f'Button ID "{str(button_id or "").strip()}" was not found in this embed. '
            "Pick one from autocomplete."
        )
    return button


def _find_option(button: dict, option_id: object) -> dict | None:
    wanted = try_parse_positive_id(option_id)
    if wanted is None:
        return None
    return next((o for o in button.get("options", []) if o.get("id") == wanted), None)


def _require_option(button: dict, option_id: object) -> dict:
    option = _find_option(button, option_id)
    if option is None:
        raise EmbedError(
            f'Option ID "{str(option_id or "").strip()}" was not found under that button. '
            "Pick one from autocomplete."
        )
    return option


def _find_plan(option: dict, plan_id: object) -> dict | None:
    wanted = try_parse_positive_id(plan_id)
    if wanted is None:
        return None
    return next((p for p in option.get("plans", []) if p.get("id") == wanted), None)


def _require_plan(option: dict, plan_id: object) -> dict:
    plan = _find_plan(option, plan_id)
    if plan is None:
        raise EmbedError(
            f'Plan ID "{str(plan_id or "").strip()}" was not found under that option. '
            "Pick one from autocomplete."
        )
    return plan


def _next_position(items: list[dict]) -> int:
    return max((int(item.get("position", 0)) for item in items), default=0) + 1


# ------------------------------------------------------------------ embeds

async def get_embed_by_name(guild_id: int, name: object) -> dict | None:
    try:
        normalized = normalize_embed_name(name)
    except EmbedError:
        return None
    g = await storage.read_guild_state(guild_id)
    return g.get("embeds", {}).get(normalized)


async def require_embed_by_name(guild_id: int, name: object) -> dict:
    embed = await get_embed_by_name(guild_id, name)
    if embed is None:
        raise EmbedError(
            f'No embed named "{str(name or "").strip()}" exists. '
            "Use /embed list to see saved embeds."
        )
    return embed


async def get_embed_by_id(guild_id: int, embed_id: object) -> dict | None:
    g = await storage.read_guild_state(guild_id)
    return _find_embed_by_id(g, embed_id)


async def list_embeds(guild_id: int) -> list[dict]:
    g = await storage.read_guild_state(guild_id)
    return sorted(g.get("embeds", {}).values(), key=lambda e: e.get("name", "").casefold())


async def create_embed(guild_id: int, data: dict) -> dict:
    def mutate(g: dict) -> dict:
        name = normalize_embed_name(data.get("name"))
        embeds = g.setdefault("embeds", {})
        if name in embeds:
            raise EmbedError(f'An embed named "{name}" already exists. Use /embed edit to change it.')

        title = normalize_optional_line(
            data.get("title"), field="Embed title", max_len=LIMITS["EMBED_TITLE"]
        )
        description = normalize_paragraph(
            data.get("description"), field="Embed description", max_len=LIMITS["EMBED_DESCRIPTION"]
        )
        color = DEFAULTS["COLOR"] if data.get("color") is None else parse_color(data.get("color"), field="Embed color")
        footer = normalize_optional_paragraph(
            data.get("footer"), field="Embed footer", max_len=LIMITS["EMBED_FOOTER"]
        )
        thumbnail = normalize_url_or_null(data.get("thumbnail"), field="Thumbnail URL")
        image = normalize_url_or_null(data.get("image"), field="Image URL")
        raw_ticket = data.get("ticket_channel_id")
        ticket_channel_id = None if raw_ticket is None else parse_positive_id(raw_ticket, "Ticket channel")
        assert_embed_total(title, description, footer or "", label="Main embed")

        g["embed_counter"] = int(g.get("embed_counter", 0)) + 1
        timestamp = _now()
        embed = {
            "id": g["embed_counter"],
            "name": name,
            "title": title,
            "description": description,
            "color": color,
            "footer": footer,
            "thumbnail": thumbnail,
            "image": image,
            "ticket_channel_id": ticket_channel_id,
            "published_channel_id": None,
            "published_message_id": None,
            "buttons": [],
            "created_at": timestamp,
            "updated_at": timestamp,
        }
        embeds[name] = embed
        return embed

    return await storage.mutate_guild_state(guild_id, mutate)


async def update_embed(guild_id: int, embed_id: object, patch: dict) -> dict:
    allowed = ["title", "description", "color", "footer", "thumbnail", "image", "ticket_channel_id"]

    def mutate(g: dict) -> dict:
        current = _require_embed_for_update(g, embed_id)
        keys = [key for key in allowed if key in patch]
        if not keys:
            raise EmbedError("Provide at least one field to change.")
        candidate = copy.deepcopy(current)
        if "title" in keys:
            candidate["title"] = normalize_optional_line(
                patch["title"], field="Embed title", max_len=LIMITS["EMBED_TITLE"]
            )
        if "description" in keys:
            candidate["description"] = normalize_optional_paragraph(
                patch["description"], field="Embed description", max_len=LIMITS["EMBED_DESCRIPTION"]
            )
        if "color" in keys:
            candidate["color"] = parse_color(patch["color"], field="Embed color")
        if "footer" in keys:
            candidate["footer"] = normalize_optional_paragraph(
                patch["footer"], field="Embed footer", max_len=LIMITS["EMBED_FOOTER"]
            )
        if "thumbnail" in keys:
            candidate["thumbnail"] = normalize_url_or_null(patch["thumbnail"], field="Thumbnail URL")
        if "image" in keys:
            candidate["image"] = normalize_url_or_null(patch["image"], field="Image URL")
        if "ticket_channel_id" in keys:
            raw = patch["ticket_channel_id"]
            candidate["ticket_channel_id"] = None if raw is None else parse_positive_id(raw, "Ticket channel")

        assert_embed_total(
            candidate["title"], candidate.get("description") or "", candidate.get("footer") or "",
            label="Main embed",
        )
        for key in keys:
            current[key] = candidate.get(key)
        current["updated_at"] = _now()
        return current

    return await storage.mutate_guild_state(guild_id, mutate)


async def set_published(guild_id: int, embed_id: object, channel_id: int | None, message_id: int | None) -> None:
    def mutate(g: dict) -> None:
        current = _require_embed_for_update(g, embed_id)
        current["published_channel_id"] = channel_id
        current["published_message_id"] = message_id

    await storage.mutate_guild_state(guild_id, mutate)


async def clear_published(guild_id: int, embed_id: object) -> None:
    def mutate(g: dict) -> None:
        current = _find_embed_by_id(g, embed_id)
        if current is None:
            return
        current["published_channel_id"] = None
        current["published_message_id"] = None

    await storage.mutate_guild_state(guild_id, mutate)


async def delete_embed(guild_id: int, embed_id: object) -> dict:
    def mutate(g: dict) -> dict:
        current = _require_embed_for_update(g, embed_id)
        embeds = g.get("embeds", {})
        name = current.get("name")
        if name in embeds:
            del embeds[name]
        else:
            for key, value in list(embeds.items()):
                if value.get("id") == current.get("id"):
                    del embeds[key]
                    break
        return current

    return await storage.mutate_guild_state(guild_id, mutate)


def structure_summary(embed: dict) -> dict:
    buttons = embed.get("buttons", [])
    options = [o for b in buttons for o in b.get("options", [])]
    plans = [p for o in options for p in o.get("plans", [])]
    return {
        "buttons": len(buttons),
        "options": len(options),
        "plans": len(plans),
        "buttons_without_options": sum(1 for b in buttons if not b.get("options")),
        "options_without_plans": sum(1 for o in options if not o.get("plans")),
    }


async def create_full_embed(guild_id: int, data: dict) -> dict:
    """Create a complete category -> location -> machine menu in one save.

    Any validation error aborts the whole save, so a partial menu is never left behind.
    """
    def mutate(g: dict) -> dict:
        name = normalize_embed_name(data.get("name"))
        embeds = g.setdefault("embeds", {})
        if name in embeds:
            raise EmbedError(f'An embed named "{name}" already exists. Delete it first or pick another name.')

        title = normalize_optional_line(
            data.get("title"), field="Embed title", max_len=LIMITS["EMBED_TITLE"]
        )
        description = normalize_paragraph(
            data.get("description"), field="Embed description", max_len=LIMITS["EMBED_DESCRIPTION"]
        )
        color = DEFAULTS["COLOR"] if data.get("color") is None else parse_color(data.get("color"), field="Embed color")
        footer = normalize_optional_paragraph(
            data.get("footer"), field="Embed footer", max_len=LIMITS["EMBED_FOOTER"]
        )
        assert_embed_total(title, description, footer or "", label="Main embed")
        raw_ticket = data.get("ticket_channel_id")
        ticket_channel_id = None if raw_ticket is None else parse_positive_id(raw_ticket, "Ticket channel")

        raw_categories = data.get("categories") or []
        if not raw_categories:
            raise EmbedError("Add at least one category before saving. Categories become the main buttons.")
        if len(raw_categories) > LIMITS["MAX_MAIN_BUTTONS"]:
            raise EmbedError(
                f"You can add at most {LIMITS['MAX_MAIN_BUTTONS']} categories (main buttons)."
            )
        categories: list[dict] = []
        seen_categories: set[str] = set()
        for index, raw in enumerate(raw_categories, 1):
            value = _validated_button(
                {
                    "label": raw.get("label"),
                    "emoji": raw.get("emoji"),
                    "style": raw.get("style") if raw.get("style") is not None else DEFAULTS["MAIN_STYLE"],
                    "level2_title": raw.get("title"),
                    "level2_description": raw.get("description"),
                    "level2_color": raw.get("color"),
                    "level2_footer": raw.get("footer"),
                    "back_label": raw.get("back_label"),
                    "back_style": raw.get("back_style"),
                },
                DEFAULTS["BACK_LABEL"],
            )
            key = value["label"].casefold()
            if key in seen_categories:
                raise EmbedError(
                    f'Category "{value["label"]}" appears more than once. Give each category a different name.'
                )
            seen_categories.add(key)
            categories.append(value)

        raw_locations = data.get("locations") or []
        if not raw_locations:
            raise EmbedError("Add at least one location before saving. Locations become the Level 2 buttons.")
        if len(raw_locations) > LIMITS["MAX_OPTIONS_PER_BUTTON"]:
            raise EmbedError(
                f"You can add at most {LIMITS['MAX_OPTIONS_PER_BUTTON']} locations, because the Back "
                "button uses one Discord button slot."
            )
        locations: list[dict] = []
        seen_locations: set[str] = set()
        for raw in raw_locations:
            value = _validated_option(
                {
                    "label": raw.get("label"),
                    "emoji": raw.get("emoji"),
                    "style": raw.get("style") if raw.get("style") is not None else DEFAULTS["OPTION_STYLE"],
                    "level3_title": raw.get("title"),
                    "level3_description": raw.get("description"),
                    "level3_color": raw.get("color"),
                    "level3_footer": raw.get("footer"),
                    "back_label": raw.get("back_label"),
                    "back_style": raw.get("back_style"),
                },
                DEFAULTS["BACK_LABEL"],
            )
            key = value["label"].casefold()
            if key in seen_locations:
                raise EmbedError(
                    f'Location "{value["label"]}" appears more than once. Give each location a different name.'
                )
            seen_locations.add(key)
            locations.append(value)

        raw_machines = data.get("machines") or []
        if not raw_machines:
            raise EmbedError("Add at least one machine line before saving.")

        def resolve_targets(raw_tokens: object, items: list[dict], field: str, field_label: str) -> list[dict]:
            tokens = [str(token).strip() for token in (raw_tokens or ["all"]) if str(token).strip()]
            if not tokens or any(token.lower() in ("all", "*") for token in tokens):
                return list(items)
            by_name = {item[field].casefold(): item for item in items}
            resolved: list[dict] = []
            seen: set[str] = set()
            for token in tokens:
                item = by_name.get(token.casefold())
                if item is None:
                    available = ", ".join(entry[field] for entry in items)
                    raise EmbedError(
                        f'Unknown {field_label} "{token}" in the quick build. Available {field_label}s: {available}.'
                    )
                key = item[field].casefold()
                if key not in seen:
                    seen.add(key)
                    resolved.append(item)
            return resolved

        plan_map: dict[tuple[str, str], list[dict]] = {
            (category["label"].casefold(), location["label"].casefold()): []
            for category in categories
            for location in locations
        }
        for index, raw in enumerate(raw_machines, 1):
            category_targets = resolve_targets(raw.get("categories"), categories, "label", "category")
            location_targets = resolve_targets(raw.get("locations"), locations, "label", "location")
            machine_name = normalize_line(
                raw.get("name"), field=f"Machine line {index} CPU/machine name", max_len=LIMITS["PLAN_NAME"]
            )
            usd_cents = raw.get("usd_cents")
            inr_paise = raw.get("inr_paise")
            if (
                not isinstance(usd_cents, int) or isinstance(usd_cents, bool) or usd_cents < 0
                or not isinstance(inr_paise, int) or isinstance(inr_paise, bool) or inr_paise < 0
            ):
                raise EmbedError(f"Machine line {index} needs valid USD and INR prices.")
            for category in category_targets:
                for location in location_targets:
                    key = (category["label"].casefold(), location["label"].casefold())
                    plans = plan_map[key]
                    if any(plan["name"].casefold() == machine_name.casefold() for plan in plans):
                        raise EmbedError(
                            f'Machine "{machine_name}" is listed more than once under '
                            f'**{category["label"]} / {location["label"]}**. Remove the duplicate line.'
                        )
                    if len(plans) >= LIMITS["MAX_PLANS_PER_OPTION"]:
                        raise EmbedError(
                            f'**{category["label"]} / {location["label"]}** has more than '
                            f'{LIMITS["MAX_PLANS_PER_OPTION"]} machine buttons. Reduce the machine lines '
                            "for that location."
                        )
                    merged = {
                        "name": machine_name,
                        "embed_title": None,
                        "price": base_price_text(usd_cents, inr_paise),
                        "ram": raw.get("ram"),
                        "cpu": machine_name,
                        "storage": raw.get("storage"),
                        "ddos": raw.get("ddos"),
                        "location": location["label"],
                        "features": raw.get("features"),
                        "description": None,
                        "emoji": None,
                        "style": DEFAULTS["PLAN_STYLE"],
                        "color": None,
                    }
                    value = _validated_plan(merged, footer)
                    plans.append({
                        **value,
                        "price_usd_cents": usd_cents,
                        "price_inr_paise": inr_paise,
                        "discount_percent": "0",
                    })

        g["embed_counter"] = int(g.get("embed_counter", 0)) + 1
        timestamp = _now()
        embed = {
            "id": g["embed_counter"],
            "name": name,
            "title": title,
            "description": description,
            "color": color,
            "footer": footer,
            "thumbnail": None,
            "image": None,
            "ticket_channel_id": ticket_channel_id,
            "published_channel_id": None,
            "published_message_id": None,
            "buttons": [],
            "created_at": timestamp,
            "updated_at": timestamp,
        }
        for category in categories:
            g["embed_button_counter"] = int(g.get("embed_button_counter", 0)) + 1
            button = {
                "id": g["embed_button_counter"],
                "position": _next_position(embed["buttons"]),
                **category,
                "options": [],
                "created_at": timestamp,
                "updated_at": timestamp,
            }
            embed["buttons"].append(button)
            for location in locations:
                g["embed_option_counter"] = int(g.get("embed_option_counter", 0)) + 1
                option = {
                    "id": g["embed_option_counter"],
                    "position": _next_position(button["options"]),
                    **location,
                    "plans": [],
                    "created_at": timestamp,
                    "updated_at": timestamp,
                }
                button["options"].append(option)
                for plan_template in plan_map[(category["label"].casefold(), location["label"].casefold())]:
                    g["embed_plan_counter"] = int(g.get("embed_plan_counter", 0)) + 1
                    plan = {
                        "id": g["embed_plan_counter"],
                        "position": _next_position(option["plans"]),
                        **plan_template,
                        "created_at": timestamp,
                        "updated_at": timestamp,
                    }
                    option["plans"].append(plan)
        embeds[name] = embed
        return embed

    return await storage.mutate_guild_state(guild_id, mutate)


# ------------------------------------------------------------------ buttons

def _validated_button(next_data: dict, back_label_fallback: str) -> dict:
    raw_back = next_data.get("back_label")
    back_source = raw_back if raw_back is not None else back_label_fallback
    value = {
        "label": normalize_line(next_data.get("label"), field="Button label", max_len=LIMITS["BUTTON_LABEL"]),
        "emoji": normalize_emoji_or_null(next_data.get("emoji"), field="Button emoji"),
        "style": parse_button_style(next_data.get("style"), field="Button style"),
        "level2_title": normalize_optional_line(
            next_data.get("level2_title"), field="Level 2 title", max_len=LIMITS["LEVEL_TITLE"]
        ),
        "level2_description": normalize_paragraph(
            next_data.get("level2_description"),
            field="Level 2 description",
            max_len=LIMITS["LEVEL_DESCRIPTION"],
        ),
        "level2_color": parse_color_or_null(next_data.get("level2_color"), field="Level 2 color"),
        "level2_footer": normalize_optional_paragraph(
            next_data.get("level2_footer"), field="Level 2 footer", max_len=LIMITS["LEVEL_FOOTER"]
        ),
        "back_label": normalize_line(back_source, field="Back button label", max_len=LIMITS["BACK_LABEL"]),
        "back_style": parse_button_style(
            next_data.get("back_style") if next_data.get("back_style") is not None
            else DEFAULTS["BACK_STYLE"],
            field="Back button style",
        ),
    }
    assert_embed_total(
        value["level2_title"] or "", value["level2_description"], value["level2_footer"] or "",
        label="Level 2 embed",
    )
    return value


async def get_button(guild_id: int, embed_id: object, button_id: object) -> dict | None:
    embed = await get_embed_by_id(guild_id, embed_id)
    if embed is None:
        return None
    return _find_button(embed, button_id)


async def add_button(guild_id: int, embed_id: object, data: dict) -> dict:
    def mutate(g: dict) -> dict:
        embed = _require_embed_for_update(g, embed_id)
        buttons = embed.setdefault("buttons", [])
        if len(buttons) >= LIMITS["MAX_MAIN_BUTTONS"]:
            raise EmbedError(
                f"This embed already has {LIMITS['MAX_MAIN_BUTTONS']} main buttons, the Discord "
                "maximum (5 rows of 5). Remove one first."
            )
        value = _validated_button(
            {
                "label": data.get("label"),
                "emoji": data.get("emoji"),
                "style": data.get("style") if data.get("style") is not None else DEFAULTS["MAIN_STYLE"],
                "level2_title": data.get("level2_title"),
                "level2_description": data.get("level2_description"),
                "level2_color": data.get("level2_color"),
                "level2_footer": data.get("level2_footer"),
                "back_label": data.get("back_label"),
                "back_style": data.get("back_style"),
            },
            DEFAULTS["BACK_LABEL"],
        )
        g["embed_button_counter"] = int(g.get("embed_button_counter", 0)) + 1
        timestamp = _now()
        button = {
            "id": g["embed_button_counter"],
            "position": _next_position(buttons),
            **value,
            "options": [],
            "created_at": timestamp,
            "updated_at": timestamp,
        }
        buttons.append(button)
        embed["updated_at"] = timestamp
        return button

    return await storage.mutate_guild_state(guild_id, mutate)


async def update_button(guild_id: int, embed_id: object, button_id: object, patch: dict) -> dict:
    allowed = [
        "label", "emoji", "style", "level2_title", "level2_description",
        "level2_color", "level2_footer", "back_label", "back_style",
    ]

    def mutate(g: dict) -> dict:
        embed = _require_embed_for_update(g, embed_id)
        current = _require_button(embed, button_id)
        keys = [key for key in allowed if key in patch]
        if not keys:
            raise EmbedError("Provide at least one field to change.")
        candidate = copy.deepcopy(current)
        for key in keys:
            candidate[key] = patch[key]
        value = _validated_button(candidate, current.get("back_label") or DEFAULTS["BACK_LABEL"])
        for key in keys:
            current[key] = value[key]
        current["updated_at"] = _now()
        embed["updated_at"] = current["updated_at"]
        return current

    return await storage.mutate_guild_state(guild_id, mutate)


async def delete_button(guild_id: int, embed_id: object, button_id: object) -> dict:
    def mutate(g: dict) -> dict:
        embed = _require_embed_for_update(g, embed_id)
        button = _require_button(embed, button_id)
        removed_options = len(button.get("options", []))
        removed_plans = sum(len(o.get("plans", [])) for o in button.get("options", []))
        embed["buttons"] = [b for b in embed.get("buttons", []) if b.get("id") != button.get("id")]
        embed["updated_at"] = _now()
        return {"button": button, "removed_options": removed_options, "removed_plans": removed_plans}

    return await storage.mutate_guild_state(guild_id, mutate)


# ------------------------------------------------------------------ options

def _validated_option(next_data: dict, back_label_fallback: str) -> dict:
    raw_back = next_data.get("back_label")
    back_source = raw_back if raw_back is not None else back_label_fallback
    value = {
        "label": normalize_line(
            next_data.get("label"), field="Option button label", max_len=LIMITS["BUTTON_LABEL"]
        ),
        "emoji": normalize_emoji_or_null(next_data.get("emoji"), field="Option button emoji"),
        "style": parse_button_style(next_data.get("style"), field="Option button style"),
        "level3_title": normalize_optional_line(
            next_data.get("level3_title"), field="Level 3 title", max_len=LIMITS["LEVEL_TITLE"]
        ),
        "level3_description": normalize_paragraph(
            next_data.get("level3_description"),
            field="Level 3 description",
            max_len=LIMITS["LEVEL_DESCRIPTION"],
        ),
        "level3_color": parse_color_or_null(next_data.get("level3_color"), field="Level 3 color"),
        "level3_footer": normalize_optional_paragraph(
            next_data.get("level3_footer"), field="Level 3 footer", max_len=LIMITS["LEVEL_FOOTER"]
        ),
        "back_label": normalize_line(back_source, field="Back button label", max_len=LIMITS["BACK_LABEL"]),
        "back_style": parse_button_style(
            next_data.get("back_style") if next_data.get("back_style") is not None
            else DEFAULTS["BACK_STYLE"],
            field="Back button style",
        ),
    }
    assert_embed_total(
        value["level3_title"] or "", value["level3_description"], value["level3_footer"] or "",
        label="Level 3 embed",
    )
    return value


async def get_option(
    guild_id: int, embed_id: object, button_id: object, option_id: object
) -> dict | None:
    button = await get_button(guild_id, embed_id, button_id)
    if button is None:
        return None
    return _find_option(button, option_id)


async def add_option(
    guild_id: int, embed_id: object, button_id: object, data: dict
) -> dict:
    def mutate(g: dict) -> dict:
        embed = _require_embed_for_update(g, embed_id)
        button = _require_button(embed, button_id)
        options = button.setdefault("options", [])
        if len(options) >= LIMITS["MAX_OPTIONS_PER_BUTTON"]:
            raise EmbedError(
                f"This category already has {LIMITS['MAX_OPTIONS_PER_BUTTON']} options. That is the "
                "maximum, because the Back button uses the 25th Discord button slot. Remove one first."
            )
        value = _validated_option(
            {
                "label": data.get("label"),
                "emoji": data.get("emoji"),
                "style": data.get("style") if data.get("style") is not None else DEFAULTS["OPTION_STYLE"],
                "level3_title": data.get("level3_title"),
                "level3_description": data.get("level3_description"),
                "level3_color": data.get("level3_color"),
                "level3_footer": data.get("level3_footer"),
                "back_label": data.get("back_label"),
                "back_style": data.get("back_style"),
            },
            DEFAULTS["BACK_LABEL"],
        )
        g["embed_option_counter"] = int(g.get("embed_option_counter", 0)) + 1
        timestamp = _now()
        option = {
            "id": g["embed_option_counter"],
            "position": _next_position(options),
            **value,
            "plans": [],
            "created_at": timestamp,
            "updated_at": timestamp,
        }
        options.append(option)
        button["updated_at"] = timestamp
        embed["updated_at"] = timestamp
        return option

    return await storage.mutate_guild_state(guild_id, mutate)


async def update_option(
    guild_id: int, embed_id: object, button_id: object, option_id: object, patch: dict
) -> dict:
    allowed = [
        "label", "emoji", "style", "level3_title", "level3_description",
        "level3_color", "level3_footer", "back_label", "back_style",
    ]

    def mutate(g: dict) -> dict:
        embed = _require_embed_for_update(g, embed_id)
        button = _require_button(embed, button_id)
        current = _require_option(button, option_id)
        keys = [key for key in allowed if key in patch]
        if not keys:
            raise EmbedError("Provide at least one field to change.")
        candidate = copy.deepcopy(current)
        for key in keys:
            candidate[key] = patch[key]
        value = _validated_option(candidate, current.get("back_label") or DEFAULTS["BACK_LABEL"])
        for key in keys:
            current[key] = value[key]
        current["updated_at"] = _now()
        button["updated_at"] = current["updated_at"]
        embed["updated_at"] = current["updated_at"]
        return current

    return await storage.mutate_guild_state(guild_id, mutate)


async def delete_option(
    guild_id: int, embed_id: object, button_id: object, option_id: object
) -> dict:
    def mutate(g: dict) -> dict:
        embed = _require_embed_for_update(g, embed_id)
        button = _require_button(embed, button_id)
        option = _require_option(button, option_id)
        removed_plans = len(option.get("plans", []))
        button["options"] = [o for o in button.get("options", []) if o.get("id") != option.get("id")]
        timestamp = _now()
        button["updated_at"] = timestamp
        embed["updated_at"] = timestamp
        return {"option": option, "removed_plans": removed_plans}

    return await storage.mutate_guild_state(guild_id, mutate)


# ------------------------------------------------------------------ plans

def _normalize_details_title(raw: object) -> str | None:
    """None = use the plan name, "" = hide the title, text = custom title."""
    if raw is None:
        return None
    if is_clear_value(raw):
        return ""
    return normalize_line(raw, field="Details title", max_len=LIMITS["EMBED_TITLE"])


def _validated_plan(next_data: dict, embed_footer: str | None) -> dict:
    value = {
        "name": normalize_line(next_data.get("name"), field="Plan name (button label)", max_len=LIMITS["PLAN_NAME"]),
        "embed_title": _normalize_details_title(next_data.get("embed_title")),
        "price": normalize_optional_line(
            next_data.get("price"), field="Monthly price", max_len=LIMITS["PLAN_PRICE"]
        ),
        "ram": normalize_optional_line(next_data.get("ram"), field="RAM", max_len=LIMITS["PLAN_RAM"]),
        "cpu": normalize_optional_line(next_data.get("cpu"), field="CPU", max_len=LIMITS["PLAN_CPU"]),
        "storage": normalize_optional_line(
            next_data.get("storage"), field="Storage", max_len=LIMITS["PLAN_STORAGE"]
        ),
        "ddos": normalize_optional_line(
            next_data.get("ddos"), field="DDoS protection", max_len=LIMITS["PLAN_DDOS"]
        ),
        "location": normalize_optional_line(
            next_data.get("location"), field="Server location", max_len=LIMITS["PLAN_LOCATION"]
        ),
        "features": normalize_optional_paragraph(
            next_data.get("features"), field="Additional features", max_len=LIMITS["PLAN_FEATURES"]
        ),
        "description": normalize_optional_paragraph(
            next_data.get("description"), field="Plan description", max_len=LIMITS["PLAN_DESCRIPTION"]
        ),
        "emoji": normalize_emoji_or_null(next_data.get("emoji"), field="Plan button emoji"),
        "style": parse_button_style(next_data.get("style"), field="Plan button style"),
        "color": parse_color_or_null(next_data.get("color"), field="Plan details color"),
    }

    formatted_features = format_features(value["features"])
    if len(formatted_features) > 1024:
        raise EmbedError(
            "Additional features are too long for one Discord field (1024 characters after bullets). "
            "Use fewer or shorter lines."
        )

    def field_len(key: str, field_value: str | None) -> int:
        return len(PLAN_FIELD_NAMES[key]) + len(field_value) if field_value else 0

    display_title = value["name"] if value["embed_title"] is None else value["embed_title"]
    total = (
        len(display_title)
        + len(value["description"] or "")
        + len(embed_footer or "")
        + field_len("price", value["price"])
        + field_len("ram", value["ram"])
        + field_len("cpu", value["cpu"])
        + field_len("storage", value["storage"])
        + field_len("ddos", value["ddos"])
        + field_len("location", value["location"])
        + (len(PLAN_FIELD_NAMES["features"]) + len(formatted_features) if value["features"] else 0)
        + len(PLAN_FIELD_NAMES["ticket"]) + 1024
        + len(PLAN_FIELD_NAMES["selected_by"]) + 40
    )
    if total > LIMITS["EMBED_TOTAL"]:
        raise EmbedError(
            f"Plan details are too long for one Discord embed (about {total} characters with the "
            f"ticket field; the limit is {LIMITS['EMBED_TOTAL']}). Shorten the description, "
            "features or specifications."
        )
    return value


async def get_plan(
    guild_id: int, embed_id: object, button_id: object, option_id: object, plan_id: object
) -> dict | None:
    option = await get_option(guild_id, embed_id, button_id, option_id)
    if option is None:
        return None
    return _find_plan(option, plan_id)


async def add_plan(
    guild_id: int, embed_id: object, button_id: object, option_id: object, data: dict
) -> dict:
    def mutate(g: dict) -> dict:
        embed = _require_embed_for_update(g, embed_id)
        button = _require_button(embed, button_id)
        option = _require_option(button, option_id)
        plans = option.setdefault("plans", [])
        if len(plans) >= LIMITS["MAX_PLANS_PER_OPTION"]:
            raise EmbedError(
                f"This option already has {LIMITS['MAX_PLANS_PER_OPTION']} plans. That is the maximum, "
                "because the Back button uses the 25th Discord button slot. Remove one first."
            )
        merged = {
            "name": data.get("name"),
            "embed_title": data.get("embed_title"),
            "price": data.get("price"),
            "ram": data.get("ram"),
            "cpu": data.get("cpu"),
            "storage": data.get("storage"),
            "ddos": data.get("ddos"),
            "location": data.get("location"),
            "features": data.get("features"),
            "description": data.get("description"),
            "emoji": data.get("emoji"),
            "style": data.get("style") if data.get("style") is not None else DEFAULTS["PLAN_STYLE"],
            "color": data.get("color"),
        }
        value = _validated_plan(merged, embed.get("footer"))
        g["embed_plan_counter"] = int(g.get("embed_plan_counter", 0)) + 1
        timestamp = _now()
        plan = {
            "id": g["embed_plan_counter"],
            "position": _next_position(plans),
            **value,
            "created_at": timestamp,
            "updated_at": timestamp,
        }
        plans.append(plan)
        option["updated_at"] = timestamp
        button["updated_at"] = timestamp
        embed["updated_at"] = timestamp
        return plan

    return await storage.mutate_guild_state(guild_id, mutate)


async def update_plan(
    guild_id: int, embed_id: object, button_id: object, option_id: object, plan_id: object, patch: dict
) -> dict:
    allowed = [
        "name", "embed_title", "price", "ram", "cpu", "storage", "ddos", "location",
        "features", "description", "emoji", "style", "color",
    ]

    def mutate(g: dict) -> dict:
        embed = _require_embed_for_update(g, embed_id)
        button = _require_button(embed, button_id)
        option = _require_option(button, option_id)
        current = _require_plan(option, plan_id)
        keys = [key for key in allowed if key in patch]
        if not keys:
            raise EmbedError("Provide at least one field to change.")
        candidate = copy.deepcopy(current)
        for key in keys:
            candidate[key] = patch[key]
        value = _validated_plan(candidate, embed.get("footer"))
        for key in keys:
            current[key] = value[key]
        if "price" in keys:
            # A manually typed price is no longer tied to the USD/INR base values.
            current["price_usd_cents"] = None
            current["price_inr_paise"] = None
            current["discount_percent"] = "0"
        current["updated_at"] = _now()
        option["updated_at"] = current["updated_at"]
        button["updated_at"] = current["updated_at"]
        embed["updated_at"] = current["updated_at"]
        return current

    return await storage.mutate_guild_state(guild_id, mutate)


async def delete_plan(
    guild_id: int, embed_id: object, button_id: object, option_id: object, plan_id: object
) -> dict:
    def mutate(g: dict) -> dict:
        embed = _require_embed_for_update(g, embed_id)
        button = _require_button(embed, button_id)
        option = _require_option(button, option_id)
        plan = _require_plan(option, plan_id)
        option["plans"] = [p for p in option.get("plans", []) if p.get("id") != plan.get("id")]
        timestamp = _now()
        option["updated_at"] = timestamp
        button["updated_at"] = timestamp
        embed["updated_at"] = timestamp
        return plan

    return await storage.mutate_guild_state(guild_id, mutate)


# ------------------------------------------------------------------ discounts

def _filter_tokens(raw: object) -> list[str] | None:
    if raw is None:
        return None
    tokens = [part.strip() for part in str(raw).split(",") if part.strip()]
    if not tokens or any(token.lower() in ("all", "*") for token in tokens):
        return None
    return tokens


def _item_matches(item: dict, tokens: list[str] | None, id_key: str, label_key: str) -> bool:
    if tokens is None:
        return True
    for token in tokens:
        if token.isdigit() and str(item.get(id_key)) == token:
            return True
        if str(item.get(label_key) or "").strip().casefold() == token.casefold():
            return True
    return False


def _check_filter_tokens(items: list[dict], tokens: list[str] | None, id_key: str, label_key: str, field: str) -> None:
    if tokens is None:
        return
    missing: list[str] = []
    for token in tokens:
        found = False
        for item in items:
            if token.isdigit() and str(item.get(id_key)) == token:
                found = True
                break
            if str(item.get(label_key) or "").strip().casefold() == token.casefold():
                found = True
                break
        if not found:
            missing.append(token)
    if missing:
        raise EmbedError(
            f'No {field} matches: {", ".join(missing)}. Pick a name from autocomplete, '
            "separate several names with commas, or leave it empty for all."
        )


async def apply_discount(
    guild_id: int,
    embed_id: object,
    *,
    percent: object,
    category: object = None,
    location: object = None,
    cpu: object = None,
) -> dict:
    """Apply or remove a discount for matching plans and update both USD and INR prices."""
    percent_value = parse_discount(percent)
    category_tokens = _filter_tokens(category)
    location_tokens = _filter_tokens(location)
    cpu_tokens = _filter_tokens(cpu)

    def mutate(g: dict) -> dict:
        embed = _require_embed_for_update(g, embed_id)
        buttons = embed.get("buttons", [])
        options_all = [option for button in buttons for option in button.get("options", [])]
        plans_all = [plan for option in options_all for plan in option.get("plans", [])]
        _check_filter_tokens(buttons, category_tokens, "id", "label", "category")
        _check_filter_tokens(options_all, location_tokens, "id", "label", "location")
        _check_filter_tokens(plans_all, cpu_tokens, "id", "name", "CPU/plan")

        updated = 0
        skipped = 0
        matched = 0
        timestamp = _now()
        for button in buttons:
            if not _item_matches(button, category_tokens, "id", "label"):
                continue
            for option in button.get("options", []):
                if not _item_matches(option, location_tokens, "id", "label"):
                    continue
                for plan in option.get("plans", []):
                    if not _item_matches(plan, cpu_tokens, "id", "name"):
                        continue
                    matched += 1
                    usd_cents = plan.get("price_usd_cents")
                    inr_paise = plan.get("price_inr_paise")
                    if (
                        not isinstance(usd_cents, int) or isinstance(usd_cents, bool) or usd_cents < 0
                        or not isinstance(inr_paise, int) or isinstance(inr_paise, bool) or inr_paise < 0
                    ):
                        skipped += 1
                        continue
                    candidate = copy.deepcopy(plan)
                    candidate["price"] = plan_price_text(usd_cents, inr_paise, percent_value)
                    candidate["discount_percent"] = normalize_percent(percent_value)
                    value = _validated_plan(candidate, embed.get("footer"))
                    plan["price"] = value["price"]
                    plan["discount_percent"] = normalize_percent(percent_value)
                    plan["updated_at"] = timestamp
                    option["updated_at"] = timestamp
                    button["updated_at"] = timestamp
                    updated += 1
        if matched == 0:
            raise EmbedError(
                "No plans matched those filters. Check the category, location and CPU names, or leave them empty for all."
            )
        if updated == 0:
            raise EmbedError(
                "The matching plans use manually typed prices and have no USD/INR base prices. "
                "Only plans created by the quick builder can take automatic USD/INR discounts."
            )
        embed["updated_at"] = timestamp
        return {
            "embed": embed.get("name"),
            "updated": updated,
            "skipped": skipped,
            "matched": matched,
            "percent": normalize_percent(percent_value),
        }

    return await storage.mutate_guild_state(guild_id, mutate)


# ------------------------------------------------------------------ in-place full edit

def _is_money(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _match_lines_to_existing(
    lines: list[dict], existing: list[dict]
) -> list[tuple[dict, dict | None]]:
    """Pair submitted lines with existing items.

    An unchanged label keeps its old item. A renamed line reuses an unmatched item
    at the same position, so options and plans stay attached. Extra lines are new,
    and unmatched items are removed.
    """
    remaining = list(existing)
    matched: dict[int, dict] = {}
    for index, line in enumerate(lines):
        wanted = str(line.get("label") or "").strip().casefold()
        for item in remaining:
            if str(item.get("label") or "").strip().casefold() == wanted:
                matched[index] = item
                remaining.remove(item)
                break
    for index in range(len(lines)):
        if index in matched:
            continue
        if not remaining:
            break
        matched[index] = remaining.pop(0)
    return [(line, matched.get(index)) for index, line in enumerate(lines)]


def _apply_categories(g: dict, embed: dict, categories: list[dict], timestamp: str) -> None:
    existing = list(embed.get("buttons", []))
    pairs = _match_lines_to_existing(categories, existing)
    if not pairs:
        raise EmbedError("Add at least one category. Categories become the main buttons.")
    result: list[dict] = []
    seen: set[str] = set()
    for line, original in pairs:
        label = normalize_line(
            line.get("label"), field="Category name", max_len=LIMITS["BUTTON_LABEL"]
        )
        key = label.casefold()
        if key in seen:
            raise EmbedError(
                f'Category "{label}" appears more than once. Give each category a different name.'
            )
        seen.add(key)
        description = normalize_paragraph(
            line.get("description") or "",
            field=f'Category "{label}" Level 2 description',
            max_len=LIMITS["LEVEL_DESCRIPTION"],
        )
        if original is not None:
            candidate = copy.deepcopy(original)
            candidate["label"] = label
            candidate["level2_description"] = description
            value = _validated_button(
                candidate, original.get("back_label") or DEFAULTS["BACK_LABEL"]
            )
            original["label"] = value["label"]
            original["level2_description"] = value["level2_description"]
            original["updated_at"] = timestamp
            item = original
        else:
            value = _validated_button(
                {
                    "label": label,
                    "emoji": None,
                    "style": DEFAULTS["MAIN_STYLE"],
                    "level2_title": None,
                    "level2_description": description,
                    "level2_color": None,
                    "level2_footer": None,
                    "back_label": DEFAULTS["BACK_LABEL"],
                    "back_style": DEFAULTS["BACK_STYLE"],
                },
                DEFAULTS["BACK_LABEL"],
            )
            g["embed_button_counter"] = int(g.get("embed_button_counter", 0)) + 1
            item = {
                "id": g["embed_button_counter"],
                "position": len(result) + 1,
                **value,
                "options": [],
                "created_at": timestamp,
                "updated_at": timestamp,
            }
        item["position"] = len(result) + 1
        result.append(item)
    embed["buttons"] = result


def _apply_locations(g: dict, embed: dict, locations: list[dict], timestamp: str) -> None:
    if not locations:
        raise EmbedError("Add at least one location. Locations become the location buttons.")
    for button in embed.get("buttons", []):
        existing = list(button.get("options", []))
        pairs = _match_lines_to_existing(locations, existing)
        result: list[dict] = []
        seen: set[str] = set()
        for line, original in pairs:
            label = normalize_line(
                line.get("label"), field="Location name", max_len=LIMITS["BUTTON_LABEL"]
            )
            key = label.casefold()
            if key in seen:
                raise EmbedError(
                    f'Location "{label}" appears more than once. Give each location a different name.'
                )
            seen.add(key)
            description = normalize_paragraph(
                line.get("description") or "",
                field=f'Location "{label}" Level 3 description',
                max_len=LIMITS["LEVEL_DESCRIPTION"],
            )
            if original is not None:
                old_label = str(original.get("label") or "")
                candidate = copy.deepcopy(original)
                candidate["label"] = label
                candidate["level3_description"] = description
                value = _validated_option(
                    candidate, original.get("back_label") or DEFAULTS["BACK_LABEL"]
                )
                original["label"] = value["label"]
                original["level3_description"] = value["level3_description"]
                if old_label.strip().casefold() != label.casefold():
                    for plan in original.get("plans", []):
                        if str(plan.get("location") or "").strip().casefold() == old_label.strip().casefold():
                            plan["location"] = label
                original["updated_at"] = timestamp
                item = original
            else:
                value = _validated_option(
                    {
                        "label": label,
                        "emoji": None,
                        "style": DEFAULTS["OPTION_STYLE"],
                        "level3_title": None,
                        "level3_description": description,
                        "level3_color": None,
                        "level3_footer": None,
                        "back_label": DEFAULTS["BACK_LABEL"],
                        "back_style": DEFAULTS["BACK_STYLE"],
                    },
                    DEFAULTS["BACK_LABEL"],
                )
                g["embed_option_counter"] = int(g.get("embed_option_counter", 0)) + 1
                item = {
                    "id": g["embed_option_counter"],
                    "position": len(result) + 1,
                    **value,
                    "plans": [],
                    "created_at": timestamp,
                    "updated_at": timestamp,
                }
            item["position"] = len(result) + 1
            result.append(item)
        button["options"] = result
        button["updated_at"] = timestamp


def _apply_machines(g: dict, embed: dict, machines: list[dict], timestamp: str) -> None:
    if not machines:
        raise EmbedError(
            "Enter at least one machine line. To remove one machine, delete its line."
        )
    buttons = embed.get("buttons", [])
    all_locations: list[str] = []
    seen_locations: set[str] = set()
    for button in buttons:
        for option in button.get("options", []):
            label = str(option.get("label") or "")
            key = label.casefold()
            if key not in seen_locations:
                seen_locations.add(key)
                all_locations.append(label)

    def resolve_buttons(raw_tokens: object) -> list[dict]:
        tokens = [str(token).strip() for token in (raw_tokens or ["all"]) if str(token).strip()]
        if not tokens or any(token.lower() in ("all", "*") for token in tokens):
            return list(buttons)
        by_name = {str(item.get("label") or "").strip().casefold(): item for item in buttons}
        resolved: list[dict] = []
        seen: set[int] = set()
        for token in tokens:
            item = by_name.get(token.casefold())
            if item is None:
                available = ", ".join(str(entry.get("label")) for entry in buttons)
                raise EmbedError(
                    f'Unknown category "{token}" in the machine edit. Available categories: {available}.'
                )
            if item["id"] not in seen:
                seen.add(item["id"])
                resolved.append(item)
        return resolved

    def resolve_locations(raw_tokens: object) -> list[str]:
        tokens = [str(token).strip() for token in (raw_tokens or ["all"]) if str(token).strip()]
        if not tokens or any(token.lower() in ("all", "*") for token in tokens):
            return list(all_locations)
        by_name = {label.casefold(): label for label in all_locations}
        resolved: list[str] = []
        seen: set[str] = set()
        for token in tokens:
            label = by_name.get(token.casefold())
            if label is None:
                available = ", ".join(all_locations)
                raise EmbedError(
                    f'Unknown location "{token}" in the machine edit. Available locations: {available}.'
                )
            key = label.casefold()
            if key not in seen:
                seen.add(key)
                resolved.append(label)
        return resolved

    desired: dict[tuple[int, int], list[dict]] = {}
    seen_names: dict[tuple[int, int], set[str]] = {}
    for index, raw in enumerate(machines, 1):
        name = normalize_line(
            raw.get("name"), field=f"Machine line {index} CPU/machine name", max_len=LIMITS["PLAN_NAME"]
        )
        usd_cents = raw.get("usd_cents")
        inr_paise = raw.get("inr_paise")
        if not _is_money(usd_cents) or not _is_money(inr_paise):
            raise EmbedError(f"Machine line {index} needs valid USD and INR prices.")
        targets_buttons = resolve_buttons(raw.get("categories"))
        targets_locations = resolve_locations(raw.get("locations"))
        for button in targets_buttons:
            for location_label in targets_locations:
                option = next(
                    (
                        item for item in button.get("options", [])
                        if str(item.get("label") or "").strip().casefold() == location_label.strip().casefold()
                    ),
                    None,
                )
                if option is None:
                    raise EmbedError(
                        f'Category "{button.get("label")}" has no location "{location_label}" '
                        f"for machine line {index}."
                    )
                target_key = (button["id"], option["id"])
                names = seen_names.setdefault(target_key, set())
                if name.casefold() in names:
                    raise EmbedError(
                        f'Machine "{name}" is listed more than once under '
                        f'**{button.get("label")} / {location_label}**. Remove the duplicate line.'
                    )
                names.add(name.casefold())
                desired.setdefault(target_key, []).append({
                    "name": name,
                    "usd_cents": usd_cents,
                    "inr_paise": inr_paise,
                    "ram": raw.get("ram"),
                    "storage": raw.get("storage"),
                    "ddos": raw.get("ddos"),
                    "features": raw.get("features"),
                })

    for button in buttons:
        for option in button.get("options", []):
            target_key = (button["id"], option["id"])
            wanted = desired.get(target_key, [])
            existing = list(option.get("plans", []))
            editable = [
                plan for plan in existing
                if _is_money(plan.get("price_usd_cents")) and _is_money(plan.get("price_inr_paise"))
            ]
            manual = [
                plan for plan in existing
                if not (_is_money(plan.get("price_usd_cents")) and _is_money(plan.get("price_inr_paise")))
            ]
            unused = list(editable)
            rebuilt: list[dict] = []
            for spec in wanted:
                match_plan = next(
                    (
                        plan for plan in unused
                        if str(plan.get("name") or "").strip().casefold() == spec["name"].casefold()
                    ),
                    None,
                )
                if match_plan is not None:
                    unused.remove(match_plan)
                    raw_percent = match_plan.get("discount_percent") or "0"
                    try:
                        percent = normalize_percent(raw_percent)
                    except EmbedError:
                        percent = "0"
                    candidate = copy.deepcopy(match_plan)
                    candidate.update({
                        "name": spec["name"],
                        "ram": spec["ram"],
                        "storage": spec["storage"],
                        "ddos": spec["ddos"],
                        "features": spec["features"],
                        "price_usd_cents": spec["usd_cents"],
                        "price_inr_paise": spec["inr_paise"],
                        "discount_percent": percent,
                        "price": plan_price_text(spec["usd_cents"], spec["inr_paise"], percent),
                    })
                    if candidate.get("cpu") in (None, match_plan.get("name")):
                        candidate["cpu"] = spec["name"]
                    value = _validated_plan(candidate, embed.get("footer"))
                    for field, field_value in value.items():
                        match_plan[field] = field_value
                    match_plan["price_usd_cents"] = spec["usd_cents"]
                    match_plan["price_inr_paise"] = spec["inr_paise"]
                    match_plan["discount_percent"] = percent
                    match_plan["updated_at"] = timestamp
                    rebuilt.append(match_plan)
                else:
                    if len(rebuilt) >= LIMITS["MAX_PLANS_PER_OPTION"]:
                        raise EmbedError(
                            f'**{button.get("label")} / {option.get("label")}** has more than '
                            f'{LIMITS["MAX_PLANS_PER_OPTION"]} machine buttons. Reduce the machine lines.'
                        )
                    merged = {
                        "name": spec["name"],
                        "embed_title": None,
                        "price": plan_price_text(spec["usd_cents"], spec["inr_paise"], "0"),
                        "ram": spec["ram"],
                        "cpu": spec["name"],
                        "storage": spec["storage"],
                        "ddos": spec["ddos"],
                        "location": option.get("label"),
                        "features": spec["features"],
                        "description": None,
                        "emoji": None,
                        "style": DEFAULTS["PLAN_STYLE"],
                        "color": None,
                    }
                    value = _validated_plan(merged, embed.get("footer"))
                    g["embed_plan_counter"] = int(g.get("embed_plan_counter", 0)) + 1
                    rebuilt.append({
                        "id": g["embed_plan_counter"],
                        "position": len(rebuilt) + 1,
                        **value,
                        "price_usd_cents": spec["usd_cents"],
                        "price_inr_paise": spec["inr_paise"],
                        "discount_percent": "0",
                        "created_at": timestamp,
                        "updated_at": timestamp,
                    })
            combined = rebuilt + manual
            if len(combined) > LIMITS["MAX_PLANS_PER_OPTION"]:
                raise EmbedError(
                    f'**{button.get("label")} / {option.get("label")}** has more than '
                    f'{LIMITS["MAX_PLANS_PER_OPTION"]} machine buttons. Reduce the machine lines.'
                )
            for position, plan in enumerate(combined, 1):
                plan["position"] = position
            option["plans"] = combined
            option["updated_at"] = timestamp
            button["updated_at"] = timestamp


async def apply_edit(
    guild_id: int,
    embed_id: object,
    *,
    main: dict | None = None,
    categories: list[dict] | None = None,
    locations: list[dict] | None = None,
    machines: list[dict] | None = None,
) -> dict:
    """Save only the edited parts of an existing embed in one atomic change.

    Items not included in the changed sections keep their IDs, options, plans,
    colors, emojis and other custom fields.
    """
    def mutate(g: dict) -> dict:
        embed = _require_embed_for_update(g, embed_id)
        timestamp = _now()
        if main is not None:
            candidate = copy.deepcopy(embed)
            if "title" in main:
                candidate["title"] = normalize_optional_line(
                    main.get("title"), field="Main embed title", max_len=LIMITS["EMBED_TITLE"]
                )
            if "description" in main:
                candidate["description"] = normalize_paragraph(
                    main.get("description"),
                    field="Main embed description",
                    max_len=LIMITS["EMBED_DESCRIPTION"],
                )
            if "footer" in main:
                candidate["footer"] = normalize_optional_paragraph(
                    main.get("footer"), field="Main embed footer", max_len=LIMITS["EMBED_FOOTER"]
                )
            if "color" in main:
                candidate["color"] = parse_color(main.get("color"), field="Main embed color")
            assert_embed_total(
                candidate.get("title") or "",
                candidate.get("description") or "",
                candidate.get("footer") or "",
                label="Main embed",
            )
            for key in ("title", "description", "footer", "color"):
                if key in main:
                    embed[key] = candidate.get(key)
            embed["updated_at"] = timestamp
        if categories is not None:
            _apply_categories(g, embed, categories, timestamp)
        if locations is not None:
            _apply_locations(g, embed, locations, timestamp)
        if machines is not None:
            _apply_machines(g, embed, machines, timestamp)
        embed["updated_at"] = timestamp
        return embed

    return await storage.mutate_guild_state(guild_id, mutate)
