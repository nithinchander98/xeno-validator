import csv
import os
import tempfile
import unittest
from zipfile import ZipFile

import pandas as pd

from app import chunker, cleaner, engine
from app.routes import (
    DEFAULT_RULE_CONFIG,
    build_error_breakdown,
    get_missing_required_columns,
)


def valid_order_rows(payment_modes: list[str]) -> pd.DataFrame:
    rows = []
    for index, payment_mode in enumerate(payment_modes, start=1):
        rows.append(
            {
                "order_id": f"ORD-{index:03d}",
                "customer_name": f"Customer {index}",
                "customer_phone": "9876543210",
                "order_date": "2026-06-19",
                "order_time": "14:30:00",
                "quantity": "2",
                "unit_price": "10.50",
                "amount": "21.00",
                "payment_mode": payment_mode,
            }
        )
    return pd.DataFrame(rows)


def csv_row_count(path: str) -> int:
    with open(path, newline="", encoding="utf-8") as csv_file:
        return sum(1 for _ in csv.DictReader(csv_file))


class AssignmentValidationTest(unittest.TestCase):
    def test_payment_modes_are_not_whitelisted(self) -> None:
        df = valid_order_rows(["UPI", "Card", "Cash", "Wallet", "NetBanking"])

        validated = engine.run_validation(df, DEFAULT_RULE_CONFIG)

        self.assertEqual(5, int(validated["_is_valid"].sum()))
        self.assertEqual(0, int((~validated["_is_valid"]).sum()))

    def test_payment_mode_is_only_rejected_when_empty(self) -> None:
        df = valid_order_rows(["UPI", ""])

        validated = engine.run_validation(df, DEFAULT_RULE_CONFIG)

        self.assertTrue(validated.loc[0, "_is_valid"])
        self.assertFalse(validated.loc[1, "_is_valid"])
        self.assertIn("Value is required", validated.loc[1, "_errors"])

    def test_phone_rules_are_configurable_by_country(self) -> None:
        rule_config = {
            "columns": {
                "customer_phone": {
                    "rules": [
                        {"type": "required"},
                        {"type": "phone", "country_code": "SG"},
                    ]
                }
            }
        }
        df = pd.DataFrame(
            {"customer_phone": ["81234567", "9876543210", "1234567"]}
        )

        validated = engine.run_validation(df, rule_config)

        self.assertTrue(validated.loc[0, "_is_valid"])
        self.assertFalse(validated.loc[1, "_is_valid"])
        self.assertFalse(validated.loc[2, "_is_valid"])

    def test_missing_required_column_invalidates_rows(self) -> None:
        df = pd.DataFrame({"order_id": ["ORD-001", "ORD-002"]})
        rule_config = {
            "columns": {
                "customer_phone": {
                    "rules": [
                        {"type": "required"},
                        {"type": "phone", "country_code": "IN"},
                    ]
                }
            }
        }

        validated = engine.run_validation(df, rule_config)

        self.assertEqual(0, int(validated["_is_valid"].sum()))
        self.assertEqual(2, int((~validated["_is_valid"]).sum()))
        self.assertIn(
            "Missing required column: customer_phone",
            validated.loc[0, "_errors"],
        )

    def test_missing_required_columns_are_counted_once_per_file(self) -> None:
        df = pd.DataFrame(
            {
                "order_id": ["ORD-001", "ORD-002"],
                "customer_name": ["Asha", "Ravi"],
                "customer_phone": ["9876543210", "9876543211"],
                "payment_mode": ["UPI", "Cash"],
            }
        )
        rule_config = {
            "columns": {
                "customer_name": {"rules": [{"type": "required"}]},
                "order_date": {"rules": [{"type": "required"}]},
                "order_time": {"rules": [{"type": "required"}]},
                "quantity": {"rules": [{"type": "required"}]},
                "unit_price": {"rules": [{"type": "required"}]},
                "amount": {"rules": [{"type": "required"}]},
            }
        }

        missing_columns = get_missing_required_columns(rule_config, set(df.columns))
        validated = engine.run_validation(df, rule_config)
        breakdown = build_error_breakdown(validated, missing_columns)

        self.assertEqual(
            ["order_date", "order_time", "quantity", "unit_price", "amount"],
            missing_columns,
        )
        self.assertEqual(5, breakdown["Missing Required Columns"])

    def test_clean_and_error_csv_counts_match_validation_counts(self) -> None:
        df = valid_order_rows(["UPI", "", "Cash"])
        validated = engine.run_validation(df, DEFAULT_RULE_CONFIG)

        with tempfile.TemporaryDirectory() as output_dir:
            result = cleaner.split_clean_and_errors(validated, output_dir, "job")

            self.assertEqual(len(df), result["clean_count"] + result["error_count"])
            self.assertEqual(result["clean_count"], csv_row_count(result["clean_path"]))
            self.assertEqual(result["error_count"], csv_row_count(result["error_path"]))

    def test_error_csv_includes_missing_required_column_names(self) -> None:
        df = pd.DataFrame({"order_id": ["ORD-001", "ORD-002"]})
        rule_config = {
            "columns": {
                "customer_phone": {"rules": [{"type": "required"}]},
                "order_date": {"rules": [{"type": "required"}]},
            }
        }
        missing_columns = get_missing_required_columns(rule_config, set(df.columns))
        validated = engine.run_validation(df, rule_config)

        with tempfile.TemporaryDirectory() as output_dir:
            result = cleaner.split_clean_and_errors(
                validated,
                output_dir,
                "job",
                missing_required_columns=missing_columns,
            )
            with open(result["error_path"], newline="", encoding="utf-8") as csv_file:
                rows = list(csv.DictReader(csv_file))

        self.assertEqual(
            "customer_phone, order_date",
            rows[0]["missing_required_columns"],
        )

    def test_chunking_preserves_all_rows_in_order(self) -> None:
        df = pd.DataFrame({"id": range(5)})

        with tempfile.TemporaryDirectory() as output_dir:
            zip_path = chunker.chunk_and_zip(df, "job", output_dir, chunk_size=2)

            self.assertIsNotNone(zip_path)
            with ZipFile(zip_path) as archive:
                names = archive.namelist()
                self.assertEqual(
                    ["job/chunk_001.csv", "job/chunk_002.csv", "job/chunk_003.csv"],
                    names,
                )
                chunk_counts = []
                chunk_values = []
                for name in names:
                    with archive.open(name) as chunk_file:
                        chunk_df = pd.read_csv(chunk_file)
                    chunk_counts.append(len(chunk_df))
                    chunk_values.extend(chunk_df["id"].tolist())

            self.assertEqual([2, 2, 1], chunk_counts)
            self.assertEqual([0, 1, 2, 3, 4], chunk_values)


if __name__ == "__main__":
    unittest.main()
