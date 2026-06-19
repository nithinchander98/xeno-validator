import os
from zipfile import ZIP_DEFLATED, ZipFile

import pandas as pd


def chunk_and_zip(
    df: pd.DataFrame,
    job_id: str,
    output_dir: str,
    chunk_size: int = 1000,
) -> str | None:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than zero")
    if len(df) <= chunk_size:
        return None

    job_output_dir = os.path.join(output_dir, job_id)
    os.makedirs(job_output_dir, exist_ok=True)

    chunk_paths: list[tuple[str, str]] = []
    for chunk_number, start in enumerate(range(0, len(df), chunk_size), start=1):
        filename = f"chunk_{chunk_number:03d}.csv"
        chunk_path = os.path.join(job_output_dir, filename)
        df.iloc[start : start + chunk_size].to_csv(chunk_path, index=False)
        chunk_paths.append((filename, chunk_path))

    zip_path = os.path.join(output_dir, f"{job_id}.zip")
    with ZipFile(zip_path, "w", compression=ZIP_DEFLATED) as archive:
        for filename, chunk_path in chunk_paths:
            archive.write(chunk_path, arcname=f"{job_id}/{filename}")

    return zip_path
