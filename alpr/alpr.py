"""ALPR microservice responsible for communicating with PlateRecognizer.

This server exposes a ``POST /process`` endpoint that accepts an image file and
returns the PlateRecognizer response together with a base64 encoded annotated
image. Results are persisted in ``alpr/output`` and forwarded to the CRM
service.
"""

from __future__ import annotations

import base64
import cgi
import io
import json
import os
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Dict, Tuple

import requests
from PIL import Image, ImageDraw, ImageFont
from dotenv import load_dotenv

import socketserver

load_dotenv()

# --- Configuration -------------------------------------------------------

PORT = 9999
BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "output"
API_URL = "https://api.platerecognizer.com/v1/plate-reader/"
CRM_URL = "http://localhost:10000/"
API_TOKEN = os.getenv("PLATEREC_TOKEN", "")

if not API_TOKEN:
    raise RuntimeError("❌ Missing environment variable PLATEREC_TOKEN")

# Ensure the output directory exists
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# --- Font Loading --------------------------------------------------------

FONT_SIZE = 30
FONT = ImageFont.load_default()
_FONT_CANDIDATES = (
    "arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "C:/Windows/Fonts/Arial.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
)
for candidate in _FONT_CANDIDATES:
    candidate_path = Path(candidate)
    if candidate_path.exists():
        try:
            FONT = ImageFont.truetype(str(candidate_path), size=FONT_SIZE)
            print(f"✅ Font loaded from {candidate_path}")
            break
        except Exception as exc:  # pragma: no cover - depends on runtime fonts
            print(f"⚠️  Warning: Could not load font {candidate_path}: {exc}")
else:
    print("⚠️  Warning: System font not found. Using default bitmap font.")


# --- Helpers -------------------------------------------------------------

def _safe_filename(name: str) -> Tuple[str, str]:
    base = name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    allowed = [c for c in base if c.isalnum() or c in ("_", ".")]
    sanitized = "".join(allowed) or "upload"
    parts = sanitized.rsplit(".", 1)
    stem = parts[0] or "upload"
    ext = parts[1].lower() if len(parts) == 2 and parts[1] else "jpg"
    return stem, ext


def call_plate_api(image_bytes: bytes) -> Dict[str, object]:
    response = requests.post(
        API_URL,
        files={"upload": ("image.jpg", image_bytes)},
        data={"regions": "br"},
        headers={"Authorization": f"Token {API_TOKEN}"},
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def draw_annotations(image_bytes: bytes, original_name: str, api_data: Dict[str, object]) -> Path:
    with Image.open(io.BytesIO(image_bytes)).convert("RGBA") as img:
        draw = ImageDraw.Draw(img)
        for result in api_data.get("results", []):
            vehicle = result.get("vehicle", {})
            vehicle_box = vehicle.get("box") if isinstance(vehicle, dict) else None
            if isinstance(vehicle_box, dict):
                shape = [
                    (vehicle_box.get("xmin", 0), vehicle_box.get("ymin", 0)),
                    (vehicle_box.get("xmax", 0), vehicle_box.get("ymax", 0)),
                ]
                draw.rectangle(shape, outline="blue", width=5)

            plate_box = result.get("box") if isinstance(result, dict) else None
            if isinstance(plate_box, dict):
                xmin = max(0, plate_box.get("xmin", 0) - 5)
                ymin = max(0, plate_box.get("ymin", 0) - 5)
                xmax = min(img.width - 1, plate_box.get("xmax", img.width - 1) + 5)
                ymax = min(img.height - 1, plate_box.get("ymax", img.height - 1) + 5)
                draw.rectangle([(xmin, ymin), (xmax, ymax)], outline="red", width=5)

                text_y = ymax + 5
                for candidate in result.get("candidates", []):
                    plate = candidate.get("plate", "N/A")
                    score = candidate.get("score", 0.0)
                    text = f"{plate} - {float(score):.3f}"
                    text_bbox = draw.textbbox((xmin, text_y), text, font=FONT)
                    draw.rectangle(text_bbox, fill=(0, 0, 0, 128))
                    draw.text((xmin, text_y), text, font=FONT, fill="red")
                    text_y += FONT_SIZE + 4

        epoch_time = int(time.time())
        stem, ext = _safe_filename(original_name)
        new_filename = f"{epoch_time}_{stem}.{ext}"
        output_path = OUTPUT_DIR / new_filename
        img.convert("RGB").save(output_path, "JPEG")
        return output_path


def process_image(file_bytes: bytes, original_name: str) -> Dict[str, object]:
    api_data = call_plate_api(file_bytes)
    output_path = draw_annotations(file_bytes, original_name, api_data)
    encoded = base64.b64encode(output_path.read_bytes()).decode("ascii")
    return {
        "image_base64": f"data:image/jpeg;base64,{encoded}",
        "api_response": api_data,
    }


def notify_crm(payload: Dict[str, object]) -> None:
    try:
        response = requests.post(CRM_URL, json=payload, timeout=5)
        response.raise_for_status()
        print(f"✅ CRM notified at {CRM_URL} (status {response.status_code})")
    except Exception as exc:  # pragma: no cover - network operations
        print(f"⚠️  Warning: Failed to notify CRM at {CRM_URL}: {exc}")


# --- HTTP Handler --------------------------------------------------------


class PlateRequestHandler(BaseHTTPRequestHandler):
    server_version = "ALPRServer/1.0"

    def _send_json(self, payload: Dict[str, object], status: HTTPStatus = HTTPStatus.OK) -> None:
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:  # noqa: N802 (method name required by BaseHTTPRequestHandler)
        if self.path != "/process":
            self.send_error(HTTPStatus.NOT_FOUND, "Not Found")
            return

        content_type = self.headers.get("Content-Type", "")
        if "multipart/form-data" not in content_type:
            self.send_error(HTTPStatus.BAD_REQUEST, "Expected multipart/form-data")
            return

        try:
            form = cgi.FieldStorage(
                fp=self.rfile,
                headers=self.headers,
                environ={
                    "REQUEST_METHOD": "POST",
                    "CONTENT_TYPE": content_type,
                    "CONTENT_LENGTH": self.headers.get("Content-Length", ""),
                },
            )
        except Exception as exc:
            self.send_error(HTTPStatus.BAD_REQUEST, f"Failed to parse form data: {exc}")
            return

        if "image" not in form:
            self.send_error(HTTPStatus.BAD_REQUEST, "Missing form field 'image'")
            return

        field = form["image"]
        if isinstance(field, list):
            field = field[0]
        if not getattr(field, "file", None):
            self.send_error(HTTPStatus.BAD_REQUEST, "Invalid file upload")
            return

        file_bytes = field.file.read()
        if not file_bytes:
            self.send_error(HTTPStatus.BAD_REQUEST, "Uploaded file is empty")
            return

        filename = field.filename or "upload.jpg"

        try:
            payload = process_image(file_bytes, filename)
        except requests.HTTPError as exc:
            error_body = exc.response.text if exc.response else str(exc)
            self.send_error(HTTPStatus.BAD_GATEWAY, f"PlateRecognizer error: {error_body}")
            return
        except Exception as exc:  # pragma: no cover - runtime errors
            self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR, f"Processing failed: {exc}")
            return

        threading.Thread(target=notify_crm, args=(payload,), daemon=True).start()
        self._send_json(payload)

    def do_GET(self) -> None:  # noqa: N802 (method name required by BaseHTTPRequestHandler)
        self.send_error(HTTPStatus.NOT_FOUND, "Not Found")

    def log_message(self, format: str, *args: object) -> None:  # pragma: no cover - logging only
        print(f"[ALPR] {self.client_address[0]} - {format % args}")


class ThreadedTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True


def run_server() -> None:
    with ThreadedTCPServer(("", PORT), PlateRequestHandler) as httpd:
        print(f"✅ ALPR server started at http://localhost:{PORT}")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n⚠️  Server shutdown requested by user. Closing...")
        finally:
            httpd.shutdown()


if __name__ == "__main__":
    run_server()
