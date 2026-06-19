import csv
import io
import tempfile
import time
import unittest

from app import job_store, routes as routes_module
from run import app


def build_csv(rows: int) -> bytes:
    output = io.StringIO()
    fieldnames = [
        "order_id",
        "customer_name",
        "customer_phone",
        "order_date",
        "order_time",
        "quantity",
        "unit_price",
        "amount",
        "payment_mode",
    ]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    for index in range(rows):
        writer.writerow(
            {
                "order_id": f"ORD-{index:04d}",
                "customer_name": f"Customer {index}",
                "customer_phone": "9876543210",
                "order_date": "2026-06-19",
                "order_time": "14:30:00",
                "quantity": "1",
                "unit_price": "25.00",
                "amount": "25.00",
                "payment_mode": "Wallet",
            }
        )
    return output.getvalue().encode("utf-8")


class RenderDeploymentFlowTest(unittest.TestCase):
    def test_upload_validation_and_downloads_work_with_temp_storage(self) -> None:
        original_paths = {
            "upload": routes_module.UPLOAD_DIR,
            "output": routes_module.OUTPUT_DIR,
            "chunk": routes_module.CHUNK_DIR,
            "chunk_size": routes_module.CHUNK_SIZE,
            "jobs_file": job_store.JOBS_FILE,
        }

        try:
            with tempfile.TemporaryDirectory() as storage_dir:
                routes_module.UPLOAD_DIR = f"{storage_dir}/uploads"
                routes_module.OUTPUT_DIR = f"{storage_dir}/outputs"
                routes_module.CHUNK_DIR = f"{storage_dir}/chunks"
                routes_module.CHUNK_SIZE = 1000
                job_store.JOBS_FILE = f"{storage_dir}/jobs.json"

                client = app.test_client()
                response = client.post(
                    "/api/upload",
                    data={
                        "file": (
                            io.BytesIO(build_csv(1001)),
                            "orders.csv",
                        )
                    },
                    content_type="multipart/form-data",
                )
                self.assertEqual(200, response.status_code)
                job_id = response.get_json()["job_id"]

                for _ in range(50):
                    status_response = client.get(f"/api/status/{job_id}")
                    self.assertEqual(200, status_response.status_code)
                    payload = status_response.get_json()
                    if payload["status"] == "done":
                        break
                    time.sleep(0.1)
                else:
                    self.fail("Timed out waiting for validation job to finish")

                stats = payload["stats"]
                self.assertEqual(1001, stats["total_rows"])
                self.assertEqual(1001, stats["valid_rows"])
                self.assertEqual(0, stats["invalid_rows"])
                self.assertEqual(2, stats["chunks_generated"])

                for file_type in ("clean", "error", "chunks"):
                    download_response = client.get(f"/api/download/{job_id}/{file_type}")
                    try:
                        self.assertEqual(200, download_response.status_code)
                        self.assertGreater(len(download_response.data), 0)
                    finally:
                        download_response.close()
        finally:
            routes_module.UPLOAD_DIR = original_paths["upload"]
            routes_module.OUTPUT_DIR = original_paths["output"]
            routes_module.CHUNK_DIR = original_paths["chunk"]
            routes_module.CHUNK_SIZE = original_paths["chunk_size"]
            job_store.JOBS_FILE = original_paths["jobs_file"]


if __name__ == "__main__":
    unittest.main()
