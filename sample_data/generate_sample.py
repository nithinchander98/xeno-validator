import argparse
import csv
import datetime
import random


COLUMNS = [
    "order_id",
    "customer_name",
    "customer_phone",
    "order_date",
    "order_time",
    "product_name",
    "quantity",
    "unit_price",
    "payment_mode",
    "amount",
]

CUSTOMER_NAMES = [
    "Aarav Sharma",
    "Ananya Iyer",
    "Arjun Mehta",
    "Diya Nair",
    "Ishaan Gupta",
    "Kavya Reddy",
    "Meera Joshi",
    "Rohan Kapoor",
    "Saanvi Patel",
    "Vikram Singh",
]

PRODUCTS = [
    ("Bluetooth Speaker", 2499.00),
    ("Cotton Bedsheet", 1299.00),
    ("Electric Kettle", 1899.00),
    ("Fitness Tracker", 3499.00),
    ("Laptop Backpack", 2199.00),
    ("Noise-Cancelling Headphones", 7999.00),
    ("Stainless Steel Bottle", 799.00),
    ("USB-C Hub", 2799.00),
    ("Wireless Mouse", 1499.00),
]

PAYMENT_MODES = ["UPI", "Credit Card", "Debit Card", "Net Banking", "COD"]
DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"]
DEFECT_TYPES = [
    "phone",
    "date",
    "time",
    "missing_name",
    "missing_payment",
    "quantity_text",
    "quantity_negative",
]


def apply_defect(row: dict[str, str | int], defect_type: str) -> None:
    if defect_type == "phone":
        row["customer_phone"] = random.choice(
            ["987654321", "98765432101", "12345"]
        )
    elif defect_type == "date":
        row["order_date"] = random.choice(
            ["31/02/2025", "2025-13-40", "not-a-date"]
        )
    elif defect_type == "time":
        row["order_time"] = random.choice(["25:61:00", "9pm-ish", "12:99"])
    elif defect_type == "missing_name":
        row["customer_name"] = ""
    elif defect_type == "missing_payment":
        row["payment_mode"] = ""
    elif defect_type == "quantity_text":
        row["quantity"] = random.choice(["many", "two", "N/A"])
        row["amount"] = "not-a-number"
    elif defect_type == "quantity_negative":
        row["quantity"] = -random.randint(1, 5)
        row["payment_mode"] = ""


def generate_transactions(rows: int, output: str) -> tuple[int, int, int]:
    random.seed(42)

    invalid_count = min(rows, round(rows * 0.30))
    invalid_indices = set(random.sample(range(rows), invalid_count))
    duplicate_candidates = sorted(index for index in invalid_indices if index > 0)
    duplicate_count = min(round(rows * 0.05), len(duplicate_candidates))
    duplicate_indices = set(random.sample(duplicate_candidates, duplicate_count))
    defect_by_index = {
        row_index: DEFECT_TYPES[position % len(DEFECT_TYPES)]
        for position, row_index in enumerate(sorted(invalid_indices))
    }

    order_ids: list[str] = []
    start_date = datetime.datetime(2024, 1, 1)

    with open(output, "w", newline="", encoding="utf-8") as output_file:
        writer = csv.DictWriter(output_file, fieldnames=COLUMNS)
        writer.writeheader()

        for index in range(rows):
            order_date = start_date + datetime.timedelta(
                days=random.randint(0, 730)
            )
            product_name, unit_price = random.choice(PRODUCTS)
            quantity = random.randint(1, 5)
            order_id = f"ORD-{index + 1:06d}"
            if index in duplicate_indices:
                order_id = random.choice(order_ids)

            row: dict[str, str | int] = {
                "order_id": order_id,
                "customer_name": random.choice(CUSTOMER_NAMES),
                "customer_phone": f"{random.randint(6, 9)}{random.randint(0, 999999999):09d}",
                "order_date": order_date.strftime(random.choice(DATE_FORMATS)),
                "order_time": f"{random.randint(0, 23):02d}:{random.randint(0, 59):02d}:{random.randint(0, 59):02d}",
                "product_name": product_name,
                "quantity": quantity,
                "unit_price": f"{unit_price:.2f}",
                "payment_mode": random.choice(PAYMENT_MODES),
                "amount": f"{quantity * unit_price:.2f}",
            }

            if index in invalid_indices:
                apply_defect(row, defect_by_index[index])
                if random.random() < 0.20:
                    secondary_defect = random.choice(DEFECT_TYPES)
                    if secondary_defect != defect_by_index[index]:
                        apply_defect(row, secondary_defect)

            writer.writerow(row)
            order_ids.append(order_id)

    clean_count = rows - invalid_count
    return clean_count, invalid_count, duplicate_count


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate reproducible transaction data for validation testing."
    )
    parser.add_argument("--rows", type=int, default=250)
    parser.add_argument("--output", default="sample_data/test_orders.csv")
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    if args.rows < 0:
        parser.error("--rows must be zero or greater")

    clean_count, invalid_count, duplicate_count = generate_transactions(
        args.rows,
        args.output,
    )
    print(f"Total rows written: {args.rows}")
    print(f"Seeded clean rows: approximately {clean_count}")
    print(f"Seeded invalid rows: approximately {invalid_count}")
    print(f"Repeated order IDs: approximately {duplicate_count}")
    print(f"Output: {args.output}")


if __name__ == "__main__":
    main()
