"""Parse and serialize the simple text blocks used by the quick-build wizard."""
from __future__ import annotations

from utils.embed_config import (
    LIMITS,
    EmbedError,
    normalize_line,
    normalize_optional_line,
    normalize_optional_paragraph,
    normalize_paragraph,
)
from utils.embed_pricing import format_minor_input, parse_money_minor

DEFAULT_LOCATION_PROMPT = "Which location do you want? Choose one below."
DEFAULT_MACHINE_PROMPT = "Choose a machine below to see its plan details."
MAX_CATEGORY_LINES = LIMITS["MAX_MAIN_BUTTONS"]
MAX_LOCATION_LINES = LIMITS["MAX_OPTIONS_PER_BUTTON"]
MAX_MACHINE_TEXT = 3900


def _lines(raw: object) -> list[tuple[int, str]]:
    if not isinstance(raw, str):
        return []
    result: list[tuple[int, str]] = []
    for number, line in enumerate(raw.splitlines(), 1):
        text = line.strip()
        if text and not text.startswith("#"):
            result.append((number, text))
    return result


def _split_label_description(line: str) -> tuple[str, str]:
    if "|" in line:
        label, description = line.split("|", 1)
        return label.strip(), description.strip()
    return line.strip(), ""


def parse_category_lines(raw: object) -> list[dict]:
    rows = _lines(raw)
    if not rows:
        raise EmbedError("Enter at least one category. Put one category on each line: `Name | Level 2 description`.")
    if len(rows) > MAX_CATEGORY_LINES:
        raise EmbedError(
            f"You can add at most {MAX_CATEGORY_LINES} categories, the Discord button limit. "
            f"You entered {len(rows)}."
        )
    result: list[dict] = []
    seen: set[str] = set()
    for number, line in rows:
        label_raw, description_raw = _split_label_description(line)
        label = normalize_line(
            label_raw, field=f"Category line {number} name", max_len=LIMITS["BUTTON_LABEL"]
        )
        key = label.casefold()
        if key in seen:
            raise EmbedError(
                f'Category "{label}" is listed more than once. Each category needs a different name.'
            )
        seen.add(key)
        if description_raw:
            description = normalize_paragraph(
                description_raw,
                field=f"Category line {number} description",
                max_len=LIMITS["LEVEL_DESCRIPTION"],
            )
        else:
            description = DEFAULT_LOCATION_PROMPT
        result.append({"label": label, "description": description})
    return result


def parse_location_lines(raw: object) -> list[dict]:
    rows = _lines(raw)
    if not rows:
        raise EmbedError("Enter at least one location. Put one location on each line: `Name | Level 3 description`.")
    if len(rows) > MAX_LOCATION_LINES:
        raise EmbedError(
            f"You can add at most {MAX_LOCATION_LINES} locations per category, because the Back button "
            f"uses one Discord button slot. You entered {len(rows)}."
        )
    result: list[dict] = []
    seen: set[str] = set()
    for number, line in rows:
        label_raw, description_raw = _split_label_description(line)
        label = normalize_line(
            label_raw, field=f"Location line {number} name", max_len=LIMITS["BUTTON_LABEL"]
        )
        key = label.casefold()
        if key in seen:
            raise EmbedError(
                f'Location "{label}" is listed more than once. Each location needs a different name.'
            )
        seen.add(key)
        if description_raw:
            description = normalize_paragraph(
                description_raw,
                field=f"Location line {number} description",
                max_len=LIMITS["LEVEL_DESCRIPTION"],
            )
        else:
            description = DEFAULT_MACHINE_PROMPT
        result.append({"label": label, "description": description})
    return result


def _selector_tokens(raw: str, *, field: str, line_number: int) -> list[str]:
    tokens = [part.strip() for part in raw.split(",") if part.strip()]
    if not tokens:
        raise EmbedError(f"Machine line {line_number} needs a {field}. Use `all` or names separated by commas.")
    if any(token.lower() in ("all", "*") for token in tokens):
        return ["all"]
    result: list[str] = []
    seen: set[str] = set()
    for token in tokens:
        key = token.casefold()
        if key not in seen:
            seen.add(key)
            result.append(token)
    return result


def _optional_cell(raw: str | None) -> str | None:
    if raw is None:
        return None
    text = raw.strip()
    if not text or text.lower() in ("-", "none"):
        return None
    return text


def parse_machine_lines(raw: object) -> list[dict]:
    rows = _lines(raw)
    if not rows:
        raise EmbedError(
            "Enter at least one machine line: "
            "`Category | Locations | CPU name | USD | INR | RAM | Storage | DDoS | Features`."
        )
    result: list[dict] = []
    for number, line in rows:
        parts = [part.strip() for part in line.split("|", 8)]
        if len(parts) < 5:
            raise EmbedError(
                f"Machine line {number} needs at least 5 columns: "
                "`Category | Locations | CPU name | USD | INR | RAM | Storage | DDoS | Features`. "
                "Use `-` for an empty optional column."
            )
        category_raw, locations_raw, name_raw, usd_raw, inr_raw = parts[:5]
        categories = _selector_tokens(category_raw, field="category", line_number=number)
        locations = _selector_tokens(locations_raw, field="location", line_number=number)
        name = normalize_line(
            name_raw, field=f"Machine line {number} CPU/machine name", max_len=LIMITS["PLAN_NAME"]
        )
        usd_cents = parse_money_minor(usd_raw, field=f"Machine line {number} USD price")
        inr_paise = parse_money_minor(inr_raw, field=f"Machine line {number} INR price")

        ram = normalize_optional_line(
            _optional_cell(parts[5] if len(parts) > 5 else None),
            field=f"Machine line {number} RAM",
            max_len=LIMITS["PLAN_RAM"],
        )
        storage = normalize_optional_line(
            _optional_cell(parts[6] if len(parts) > 6 else None),
            field=f"Machine line {number} storage",
            max_len=LIMITS["PLAN_STORAGE"],
        )
        ddos = normalize_optional_line(
            _optional_cell(parts[7] if len(parts) > 7 else None),
            field=f"Machine line {number} DDoS protection",
            max_len=LIMITS["PLAN_DDOS"],
        )
        features = normalize_optional_paragraph(
            _optional_cell(parts[8] if len(parts) > 8 else None),
            field=f"Machine line {number} features",
            max_len=LIMITS["PLAN_FEATURES"],
        )
        result.append({
            "categories": categories,
            "locations": locations,
            "name": name,
            "usd_cents": usd_cents,
            "inr_paise": inr_paise,
            "ram": ram,
            "storage": storage,
            "ddos": ddos,
            "features": features,
        })
    return result


def _inline(text: str) -> str:
    return str(text).replace("\r\n", "\n").replace("\r", "\n").replace("\\n", "\n").replace("\n", "\\n")


def serialize_category_lines(categories: list[dict]) -> str:
    lines: list[str] = []
    for category in categories:
        label = category.get("label") or ""
        description = category.get("description") or ""
        if not description or description == DEFAULT_LOCATION_PROMPT:
            lines.append(label)
        else:
            lines.append(f"{label} | {_inline(description)}")
    return "\n".join(lines)


def serialize_location_lines(locations: list[dict]) -> str:
    lines: list[str] = []
    for location in locations:
        label = location.get("label") or ""
        description = location.get("description") or ""
        if not description or description == DEFAULT_MACHINE_PROMPT:
            lines.append(label)
        else:
            lines.append(f"{label} | {_inline(description)}")
    return "\n".join(lines)


def _is_money(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def saved_machine_lines(embed: dict) -> list[dict]:
    """Turn a saved embed's plans (with USD/INR base prices) back into machine lines.

    Identical plans are grouped across categories/locations so the edit popup stays short.
    Plans with manually typed prices are left out; the edit save preserves them.
    """
    buttons = embed.get("buttons", [])
    category_order = [str(button.get("label") or "") for button in buttons]
    location_order: list[str] = []
    seen_locations: set[str] = set()
    for button in buttons:
        for option in button.get("options", []):
            label = str(option.get("label") or "")
            key = label.casefold()
            if key not in seen_locations:
                seen_locations.add(key)
                location_order.append(label)

    groups: dict[tuple, dict[tuple[str, str], tuple[str, str, dict]]] = {}
    group_order: list[tuple] = []
    for button in buttons:
        category = str(button.get("label") or "")
        for option in button.get("options", []):
            location = str(option.get("label") or "")
            for plan in option.get("plans", []):
                usd_cents = plan.get("price_usd_cents")
                inr_paise = plan.get("price_inr_paise")
                if not _is_money(usd_cents) or not _is_money(inr_paise):
                    continue
                spec = {
                    "name": str(plan.get("name") or ""),
                    "usd_cents": usd_cents,
                    "inr_paise": inr_paise,
                    "ram": plan.get("ram"),
                    "storage": plan.get("storage"),
                    "ddos": plan.get("ddos"),
                    "features": plan.get("features"),
                }
                key = (
                    spec["name"], spec["usd_cents"], spec["inr_paise"], spec["ram"],
                    spec["storage"], spec["ddos"], spec["features"],
                )
                if key not in groups:
                    groups[key] = {}
                    group_order.append(key)
                groups[key][(category.casefold(), location.casefold())] = (category, location, spec)

    lines: list[dict] = []
    for key in group_order:
        entries = groups[key]
        by_category: dict[str, list[str]] = {}
        for category, location, _spec in entries.values():
            bucket = by_category.setdefault(category, [])
            if location not in bucket:
                bucket.append(location)
        categories = [label for label in category_order if label in by_category]
        location_sets: dict[tuple[str, ...], list[str]] = {}
        set_order: list[tuple[str, ...]] = []
        for category in categories:
            present = set(by_category[category])
            ordered = tuple(label for label in location_order if label in present)
            if ordered not in location_sets:
                location_sets[ordered] = []
                set_order.append(ordered)
            location_sets[ordered].append(category)
        spec = next(iter(entries.values()))[2]
        for ordered_locations in set_order:
            group_categories = location_sets[ordered_locations]
            all_categories = (
                len(group_categories) == len(category_order) and set(group_categories) == set(category_order)
            )
            all_locations = (
                len(ordered_locations) == len(location_order)
                and set(ordered_locations) == set(location_order)
            )
            lines.append({
                "categories": ["all"] if all_categories else list(group_categories),
                "locations": ["all"] if all_locations else list(ordered_locations),
                **spec,
            })
    return lines


def serialize_machine_lines(machines: list[dict]) -> str:
    lines: list[str] = []
    for machine in machines:
        categories = machine.get("categories") or ["all"]
        locations = machine.get("locations") or ["all"]
        category_text = "all" if categories == ["all"] else ", ".join(categories)
        location_text = "all" if locations == ["all"] else ", ".join(locations)
        columns = [
            category_text,
            location_text,
            str(machine.get("name") or ""),
            format_minor_input(int(machine.get("usd_cents") or 0)),
            format_minor_input(int(machine.get("inr_paise") or 0)),
        ]
        optional = [
            machine.get("ram"),
            machine.get("storage"),
            machine.get("ddos"),
            machine.get("features"),
        ]
        values = [str(value).replace("\r\n", "\n").replace("\r", "\n") if value is not None else None for value in optional]
        while values and values[-1] is None:
            values.pop()
        for value in values:
            if value is None:
                columns.append("-")
            else:
                columns.append(_inline(value))
        lines.append(" | ".join(columns))
    return "\n".join(lines)
