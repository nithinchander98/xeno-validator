import os

from flask import Flask, send_from_directory

from app.routes import api_bp
from config import CHUNK_DIR, OUTPUT_DIR, UPLOAD_DIR


os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs(CHUNK_DIR, exist_ok=True)

app = Flask(__name__, static_folder="frontend", static_url_path="")
app.config["MAX_CONTENT_LENGTH"] = int(os.environ.get("MAX_FILE_MB", 50)) * 1024 * 1024
app.register_blueprint(api_bp, url_prefix="/api")


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
