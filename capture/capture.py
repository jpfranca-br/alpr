"""Capture service that serves the demo UI and forwards requests to ALPR."""

from __future__ import annotations

import json
import os
import random
import socketserver
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler
from pathlib import Path
from typing import Dict

import requests

PORT = 9998
BASE_DIR = Path(__file__).resolve().parent
IMAGE_DIR = BASE_DIR / "images"
ALPR_ENDPOINT = "http://localhost:9999/process"


class CaptureHandler(SimpleHTTPRequestHandler):
    server_version = "CaptureServer/1.0"

    def __init__(self, *args, directory: str | os.PathLike[str] | None = None, **kwargs):
        if directory is None:
            directory = str(BASE_DIR)
        super().__init__(*args, directory=directory, **kwargs)

    def _send_json(self, payload: Dict[str, object], status: HTTPStatus = HTTPStatus.OK) -> None:
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _forward_to_alpr(self, file_bytes: bytes, filename: str) -> Dict[str, object]:
        response = requests.post(
            ALPR_ENDPOINT,
            files={"image": (filename, file_bytes)},
            timeout=60,
        )
        response.raise_for_status()
        return response.json()

    def do_GET(self) -> None:  # noqa: N802 - method name defined by BaseHTTPRequestHandler
        if self.path == "/api/random":
            try:
                payload = self._handle_random_request()
            except FileNotFoundError:
                self.send_error(HTTPStatus.NOT_FOUND, "No images available")
                return
            except requests.RequestException as exc:
                self.send_error(HTTPStatus.BAD_GATEWAY, f"Failed to reach ALPR service: {exc}")
                return
            self._send_json(payload)
            return

        super().do_GET()

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/api/process":
            self.send_error(HTTPStatus.NOT_FOUND, "Not Found")
            return

        content_type = self.headers.get("Content-Type", "")
        if "multipart/form-data" not in content_type:
            self.send_error(HTTPStatus.BAD_REQUEST, "Expected multipart/form-data")
            return

        try:
            import cgi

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
            payload = self._forward_to_alpr(file_bytes, filename)
        except requests.HTTPError as exc:
            body = exc.response.text if exc.response else str(exc)
            self.send_error(HTTPStatus.BAD_GATEWAY, f"ALPR error: {body}")
            return
        except requests.RequestException as exc:
            self.send_error(HTTPStatus.BAD_GATEWAY, f"Failed to reach ALPR service: {exc}")
            return

        self._send_json(payload)

    def _handle_random_request(self) -> Dict[str, object]:
        if not IMAGE_DIR.exists():
            raise FileNotFoundError("Image directory not found")

        candidates = [path for path in IMAGE_DIR.iterdir() if path.is_file()]
        if not candidates:
            raise FileNotFoundError("No images available")

        random_path = random.choice(candidates)
        file_bytes = random_path.read_bytes()
        return self._forward_to_alpr(file_bytes, random_path.name)

    def log_message(self, format: str, *args: object) -> None:  # pragma: no cover - logging only
        print(f"[CAPTURE] {self.client_address[0]} - {format % args}")


class ThreadedTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True


def run_server() -> None:
    handler = partial(CaptureHandler, directory=str(BASE_DIR))
    with ThreadedTCPServer(("", PORT), handler) as httpd:
        print(f"✅ Capture server started at http://localhost:{PORT}")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n⚠️  Server shutdown requested by user. Closing...")
        finally:
            httpd.shutdown()


if __name__ == "__main__":
    run_server()
