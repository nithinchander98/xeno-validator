import os

import pandas as pd


def split_clean_and_errors(
    df: pd.DataFrame,
    output_dir: str,
    job_id: str,
    missing_required_columns: list[str] | None = None,
) -> dict:
    os.makedirs(output_dir, exist_ok=True)

    original_columns = [
        column for column in df.columns if column not in {"_errors", "_is_valid"}
    ]
    clean_rows = df.loc[df["_is_valid"], original_columns].copy()

    error_rows = df.loc[~df["_is_valid"]].copy()
    error_rows["error_reasons"] = error_rows["_errors"].apply("; ".join)
    if missing_required_columns:
        error_rows["missing_required_columns"] = ", ".join(missing_required_columns)
        original_columns = original_columns + ["missing_required_columns"]
    error_rows = error_rows[original_columns + ["error_reasons"]]

    clean_path = os.path.join(output_dir, f"clean_{job_id}.csv")
    error_path = os.path.join(output_dir, f"error_{job_id}.csv")
    clean_rows.to_csv(clean_path, index=False)
    error_rows.to_csv(error_path, index=False)

    return {
        "clean_path": clean_path,
        "error_path": error_path,
        "clean_count": len(clean_rows),
        "error_count": len(error_rows),
    }
