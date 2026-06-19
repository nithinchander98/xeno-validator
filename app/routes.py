import json
import math
import os
import queue
import threading
import time
import uuid
from collections import Counter
from collections.abc import Iterator
from typing import Any

import pandas as pd
from flask import Blueprint, Response, jsonify, request, send_file, stream_with_context
from werkzeug.utils import secure_filename

from app import chunker, cleaner, engine, job_store
from app.rules_registry import PHONE_RULES
from config import CHUNK_DIR, CHUNK_SIZE, MAX_FILE_MB, OUTPUT_DIR, UPLOAD_DIR


api_bp = Blueprint("api", __name__)

ERROR_CATEGORIES = [
    "Missing Values",
    "Invalid Phone Numbers",
    "Invalid Date Formats",
    "Invalid Time Formats",
    "Duplicate Records",
    "Invalid Data Formats",
    "Missing Required Columns",
]
DEFAULT_RULE_CONFIG: dict[str, Any] = {
    "columns": {
        "customer_phone": {
            "rules": [
                {"type": "required"},
                {"type": "phone", "country_code": "IN"},
            ]
        },
        "order_date": {
            "rules": [
                {"type": "required"},
                {
                    "type": "date",
                    "date_formats": ["%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"],
                },
            ]
        },
        "order_time": {"rules": [{"type": "required"}, {"type": "time"}]},
        "order_id": {"rules": [{"type": "required"}, {"type": "duplicate"}]},
        "quantity": {
            "rules": [
                {"type": "required"},
                {"type": "dtype", "expected_type": "int"},
            ]
        },
        "unit_price": {
            "rules": [
                {"type": "required"},
                {"type": "dtype", "expected_type": "float"},
            ]
        },
        "amount": {
            "rules": [
                {"type": "required"},
                {"type": "dtype", "expected_type": "float"},
            ]
        },
        "customer_name": {"rules": [{"type": "required"}]},
        "payment_mode": {"rules": [{"type": "required"}]},
    }
}
JOB_QUEUES: dict[str, queue.Queue[str]] = {}


def is_required_column(column_config: dict[str, Any]) -> bool:
    return any(
        rule_definition.get("type") == "required"
        for rule_definition in column_config.get("rules", [])
    )


def get_missing_required_columns(
    rule_config: dict,
    source_columns: set[str],
) -> list[str]:
    columns_config = rule_config.get("columns", {})
    if not isinstance(columns_config, dict):
        return []
    return [
        column
        for column, column_config in columns_config.items()
        if column not in source_columns and is_required_column(column_config)
    ]


def categorize_error(error_message: str) -> str:
    lowered = error_message.lower()
    if "missing required column" in lowered:
        return "Missing Required Columns"
    if "required" in lowered:
        return "Missing Values"
    if "phone" in lowered or "country code" in lowered:
        return "Invalid Phone Numbers"
    if "date" in lowered:
        return "Invalid Date Formats"
    if "time" in lowered:
        return "Invalid Time Formats"
    if "duplicate" in lowered:
        return "Duplicate Records"
    if "cast" in lowered or "type" in lowered:
        return "Invalid Data Formats"
    return error_message


def build_error_breakdown(
    validated_df: pd.DataFrame,
    missing_required_columns: list[str] | None = None,
) -> dict[str, int]:
    breakdown = Counter({category: 0 for category in ERROR_CATEGORIES})
    for row_errors in validated_df["_errors"]:
        for error_message in row_errors:
            if "missing required column" in error_message.lower():
                continue
            breakdown[categorize_error(error_message)] += 1
    breakdown["Missing Required Columns"] = len(missing_required_columns or [])
    return dict(sorted(breakdown.items(), key=lambda item: item[1], reverse=True))


def process_job(job_id: str, upload_path: str, rule_config: dict) -> None:
    started_at = time.perf_counter()
    job_queue = JOB_QUEUES.setdefault(job_id, queue.Queue())

    try:
        source_df = pd.read_csv(upload_path)
        total_rows = len(source_df)
        missing_required_columns = get_missing_required_columns(
            rule_config,
            set(source_df.columns),
        )
        processed_rows = 0
        last_progress = 0

        def log_progress(message: str) -> None:
            nonlocal processed_rows, last_progress
            processed_rows += 1
            job_queue.put(message)
            progress = int(processed_rows / max(total_rows, 1) * 80)
            if progress != last_progress:
                job_store.update_job(job_id, progress=progress)
                last_progress = progress

        validated_df = engine.run_validation(
            source_df,
            rule_config,
            log_callback=log_progress,
        )
        job_store.update_job(job_id, progress=80)

        split_result = cleaner.split_clean_and_errors(
            validated_df,
            OUTPUT_DIR,
            job_id,
            missing_required_columns=missing_required_columns,
        )
        job_store.update_job(job_id, progress=90)

        chunk_zip_path = chunker.chunk_and_zip(
            source_df,
            job_id,
            CHUNK_DIR,
            CHUNK_SIZE,
        )
        chunks_generated = (
            math.ceil(total_rows / CHUNK_SIZE)
            if chunk_zip_path is not None
            else 0
        )
        error_breakdown = build_error_breakdown(
            validated_df,
            missing_required_columns,
        )
        stats = {
            "total_rows": total_rows,
            "valid_rows": split_result["clean_count"],
            "invalid_rows": split_result["error_count"],
            "error_breakdown": error_breakdown,
            "missing_required_columns": missing_required_columns,
            "chunks_generated": chunks_generated,
            "processing_time_seconds": round(time.perf_counter() - started_at, 3),
        }
        job_store.update_job(
            job_id,
            status="done",
            progress=100,
            stats=stats,
            clean_path=split_result["clean_path"],
            error_path=split_result["error_path"],
            chunk_zip_path=chunk_zip_path,
        )
    except Exception as error:
        job_store.update_job(
            job_id,
            status="error",
            stats={"message": str(error)},
        )
    finally:
        job_queue.put("__DONE__")


@api_bp.post("/upload")
def upload() -> Response | tuple[Response, int]:
    uploaded_file = request.files.get("file")
    if uploaded_file is None or not uploaded_file.filename:
        return jsonify({"error": "A CSV file is required"}), 400

    filename = secure_filename(uploaded_file.filename)
    if not filename or not filename.lower().endswith(".csv"):
        return jsonify({"error": "Only CSV files are accepted"}), 400

    uploaded_file.stream.seek(0, os.SEEK_END)
    file_size = uploaded_file.stream.tell()
    uploaded_file.stream.seek(0)
    if file_size > MAX_FILE_MB * 1024 * 1024:
        return jsonify({"error": f"File exceeds {MAX_FILE_MB} MB"}), 413

    raw_rule_config = request.form.get("rules_config")
    if raw_rule_config is None:
        rule_config = DEFAULT_RULE_CONFIG
    else:
        try:
            rule_config = json.loads(raw_rule_config)
        except json.JSONDecodeError:
            return jsonify({"error": "rules_config must be valid JSON"}), 400
        if not isinstance(rule_config, dict):
            return jsonify({"error": "rules_config must be a JSON object"}), 400

    job_id = uuid.uuid4().hex
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    upload_path = os.path.join(UPLOAD_DIR, f"{job_id}_{filename}")
    uploaded_file.save(upload_path)

    JOB_QUEUES[job_id] = queue.Queue()
    job_store.create_job(job_id, filename)
    worker = threading.Thread(
        target=process_job,
        args=(job_id, upload_path, rule_config),
        daemon=True,
    )
    worker.start()

    return jsonify({"job_id": job_id})


@api_bp.get("/status/<job_id>")
def status(job_id: str) -> Response | tuple[Response, int]:
    job = job_store.get_job(job_id)
    if job is None:
        return jsonify({"error": "Job not found"}), 404
    return jsonify(
        {
            "status": job["status"],
            "progress": job["progress"],
            "stats": job["stats"],
        }
    )


@api_bp.get("/stream/<job_id>")
def stream(job_id: str) -> Response | tuple[Response, int]:
    job_queue = JOB_QUEUES.get(job_id)
    if job_store.get_job(job_id) is None or job_queue is None:
        return jsonify({"error": "Job not found"}), 404

    def generate() -> Iterator[str]:
        while True:
            try:
                message = job_queue.get(timeout=30)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue
            yield f"data: {message}\n\n"
            if message == "__DONE__":
                break

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@api_bp.get("/download/<job_id>/<file_type>")
def download(job_id: str, file_type: str) -> Response | tuple[Response, int]:
    job = job_store.get_job(job_id)
    path_fields = {
        "clean": "clean_path",
        "error": "error_path",
        "chunks": "chunk_zip_path",
    }
    path_field = path_fields.get(file_type)
    if job is None or path_field is None:
        return jsonify({"error": "File not found"}), 404

    file_path = job.get(path_field)
    if not file_path or not os.path.isfile(file_path):
        return jsonify({"error": "File not found"}), 404
    return send_file(file_path, as_attachment=True)


@api_bp.get("/history")
def history() -> Response:
    return jsonify({"jobs": job_store.list_jobs()})


@api_bp.get("/config/countries")
def get_countries() -> Response:
    return jsonify(PHONE_RULES)


@api_bp.post("/config/countries")
def add_country() -> Response | tuple[Response, int]:
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": "JSON body is required"}), 400

    code = body.get("code")
    length = body.get("length")
    if (
        not isinstance(code, str)
        or not code.strip()
        or not isinstance(length, int)
        or isinstance(length, bool)
        or length <= 0
    ):
        return jsonify({"error": "code and positive integer length are required"}), 400

    PHONE_RULES[code.strip().upper()] = {"length": length}
    return jsonify(PHONE_RULES)
