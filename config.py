import os

from dotenv import load_dotenv


load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STORAGE_DIR = os.environ.get("XENO_STORAGE_DIR", os.path.join(BASE_DIR, "storage"))
UPLOAD_DIR = os.environ.get("XENO_UPLOAD_DIR", os.path.join(STORAGE_DIR, "uploads"))
OUTPUT_DIR = os.environ.get("XENO_OUTPUT_DIR", os.path.join(STORAGE_DIR, "outputs"))
CHUNK_DIR = os.environ.get("XENO_CHUNK_DIR", os.path.join(STORAGE_DIR, "chunks"))

CHUNK_SIZE = int(os.environ.get("CHUNK_SIZE", "1000"))
MAX_FILE_MB = int(os.environ.get("MAX_FILE_MB", "50"))
