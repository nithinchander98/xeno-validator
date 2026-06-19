"""Rules are configuration data interpreted by a single dispatch loop.

New columns and countries require zero code changes, and new check types require
one function plus one registry entry.
"""

from collections.abc import Callable
from typing import Any

import pandas as pd

from app.rules_registry import RULE_FUNCTIONS


def _is_required_column(column_config: dict[str, Any]) -> bool:
    return any(
        rule_definition.get("type") == "required"
        for rule_definition in column_config.get("rules", [])
    )


def run_validation(
    df: pd.DataFrame,
    rule_config: dict,
    log_callback: Callable[[str], None] | None = None,
) -> pd.DataFrame:
    errors: list[list[str]] = [[] for _ in range(len(df))]
    df["_errors"] = errors

    columns_config: dict[str, dict[str, Any]] = rule_config.get("columns", {})
    for column, column_config in columns_config.items():
        if column not in df.columns:
            if _is_required_column(column_config):
                for row_errors in errors:
                    row_errors.append(f"Missing required column: {column}")
            continue

        values = df[column].tolist()
        for rule_definition in column_config.get("rules", []):
            rule_type = rule_definition["type"]
            validator = RULE_FUNCTIONS[rule_type]
            params = {
                key: value
                for key, value in rule_definition.items()
                if key != "type"
            }
            params.setdefault("column", column)

            for row_position, value in enumerate(values):
                is_valid, error_message = validator(value, params)
                if not is_valid:
                    errors[row_position].append(error_message)

    df["_is_valid"] = df["_errors"].apply(len) == 0

    if log_callback is not None:
        for row_position, row_errors in enumerate(errors):
            error_count = len(row_errors)
            message = (
                f"Row {row_position} — {error_count} errors"
                if error_count
                else f"Row {row_position} — valid"
            )
            log_callback(message)

    return df
