from collections.abc import Callable, Hashable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass
class Rule:
    name: str
    column: str
    rule_type: str
    params: dict
    severity: str = "error"


PHONE_RULES: dict[str, dict[str, int]] = {
    "IN": {"length": 10},
    "SG": {"length": 8},
}


def validate_required(value: Any, params: dict) -> tuple[bool, str]:
    if value is None or str(value).strip().lower() in {"", "nan"}:
        return False, "Value is required"
    return True, ""


def validate_phone(value: Any, params: dict) -> tuple[bool, str]:
    country_code = params["country_code"]
    country_rules = PHONE_RULES.get(country_code)
    if country_rules is None:
        return False, f"Unsupported country code: {country_code}"

    phone = str(value).strip()
    expected_length = country_rules["length"]
    if not phone.isdigit() or len(phone) != expected_length:
        return False, f"Phone must contain exactly {expected_length} digits"
    return True, ""


def validate_date(value: Any, params: dict) -> tuple[bool, str]:
    date_formats = params["date_formats"]
    for date_format in date_formats:
        try:
            datetime.strptime(str(value).strip(), date_format)
            return True, ""
        except (TypeError, ValueError):
            continue
    return False, f"Date does not match any accepted format: {date_formats}"


def validate_time(value: Any, params: dict) -> tuple[bool, str]:
    time_formats = params.get(
        "time_formats",
        ["%H:%M:%S", "%H:%M", "%I:%M %p"],
    )
    for time_format in time_formats:
        try:
            datetime.strptime(str(value).strip(), time_format)
            return True, ""
        except (TypeError, ValueError):
            continue
    return False, f"Time does not match any accepted format: {time_formats}"


def _resolve_type(expected_type: Any) -> Callable[[Any], Any]:
    type_map: dict[str, Callable[[Any], Any]] = {
        "bool": bool,
        "float": float,
        "int": int,
        "str": str,
    }
    if isinstance(expected_type, str):
        caster = type_map.get(expected_type.lower())
        if caster is None:
            raise TypeError(f"Unsupported expected type: {expected_type}")
        return caster
    if callable(expected_type):
        return expected_type
    raise TypeError("expected_type must be a type or supported type name")


def validate_dtype(value: Any, params: dict) -> tuple[bool, str]:
    expected_type = params["expected_type"]
    try:
        caster = _resolve_type(expected_type)
        caster(value)
        return True, ""
    except (TypeError, ValueError):
        type_name = (
            expected_type
            if isinstance(expected_type, str)
            else getattr(expected_type, "__name__", str(expected_type))
        )
        return False, f"Value cannot be cast to {type_name}"


def _duplicate_key(value: Any, columns: tuple[str, ...]) -> Hashable:
    if len(columns) > 1:
        if isinstance(value, Mapping):
            candidate: Any = tuple(value.get(column) for column in columns)
        elif hasattr(value, "get"):
            candidate = tuple(value.get(column) for column in columns)
        elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
            candidate = tuple(value)
        else:
            candidate = value
    else:
        candidate = value

    try:
        hash(candidate)
        return candidate
    except TypeError:
        return repr(candidate)


def validate_duplicate(value: Any, params: dict) -> tuple[bool, str]:
    column = str(params.get("column", params.get("_column", "")))
    columns = tuple(params.get("columns", [column]))
    seen_by_columns: dict[tuple[str, ...], set[Hashable]] = params.setdefault(
        "_seen_values", {}
    )
    seen_values = seen_by_columns.setdefault(columns, set())
    value_key = _duplicate_key(value, columns)

    if value_key in seen_values:
        return False, f"Duplicate value for columns: {', '.join(columns)}"
    seen_values.add(value_key)
    return True, ""


RULE_FUNCTIONS: dict[
    str, Callable[[Any, dict], tuple[bool, str]]
] = {
    "required": validate_required,
    "phone": validate_phone,
    "date": validate_date,
    "time": validate_time,
    "dtype": validate_dtype,
    "duplicate": validate_duplicate,
}
