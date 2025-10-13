"""CRM server for handling license plate visits.

This module exposes an HTTP server that listens on port 10000 and accepts
JSON payloads produced by ``server.py``. Each payload contains a list of car
recognition results along with their candidate license plates. The CRM server
persists visits in a lightweight SQLite database with the schema
``{"plate": str, "visit_date": str}``.

Processing rules:
* Candidates with a score lower than 0.7 are ignored.
* If any candidate for a car already exists in the database, a new visit is
  recorded for that plate.
* Otherwise the candidate with the highest score (≥ 0.7) creates a new entry.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from dotenv import load_dotenv
load_dotenv()

import requests

SCORE_THRESHOLD = 0.7
PORT = 10000

# Path to the static dashboard served by the CRM microservice.
CRM_HTML_PATH = Path(__file__).with_name("index.html")

# SQLite database storing visit records.
DB_PATH = Path(__file__).with_name("crm.db")
DB_CONNECTION = sqlite3.connect(DB_PATH, check_same_thread=False)
DB_CONNECTION.row_factory = sqlite3.Row
DB_LOCK = threading.Lock()


def _initialize_database() -> None:
    """Create the visits table if it doesn't already exist."""

    with DB_CONNECTION:
        DB_CONNECTION.execute(
            """
            CREATE TABLE IF NOT EXISTS visits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plate TEXT NOT NULL,
                visit_date TEXT NOT NULL
            )
            """
        )


_initialize_database()


logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")
LOGGER = logging.getLogger(__name__)


TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
TELEGRAM_API_URL = (
    f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    if TELEGRAM_BOT_TOKEN
    else None
)

if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
    LOGGER.info("Telegram notifications enabled for chat %s", TELEGRAM_CHAT_ID)
else:
    LOGGER.info(
        "Telegram notifications disabled. Provide TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID to enable."
    )


def _fetch_all_visits_locked() -> List[Dict[str, str]]:
    """Return all visits in insertion order. Caller must hold ``DB_LOCK``."""

    cursor = DB_CONNECTION.execute(
        "SELECT plate, visit_date FROM visits ORDER BY id ASC"
    )
    rows = cursor.fetchall()
    return [dict(row) for row in rows]


def get_visits_snapshot() -> List[Dict[str, str]]:
    """Return a thread-safe copy of the stored visits."""

    with DB_LOCK:
        return _fetch_all_visits_locked()


def _build_consolidated(visits: List[Dict[str, str]]) -> List[Dict[str, Any]]:
    """Aggregate visit records by plate."""

    consolidated: Dict[str, Dict[str, Any]] = {}
    for visit in visits:
        plate = visit.get("plate")
        visit_date = visit.get("visit_date")
        if not plate or not visit_date:
            continue

        record = consolidated.setdefault(
            plate,
            {"plate": plate, "last_visit": visit_date, "number_of_visits": 0},
        )
        record["number_of_visits"] += 1
        if visit_date > record["last_visit"]:
            record["last_visit"] = visit_date

    return sorted(consolidated.values(), key=lambda item: item["plate"])


def get_consolidated_snapshot() -> List[Dict[str, Any]]:
    """Return a consolidated view of the visits grouped by plate."""

    with DB_LOCK:
        visits_copy = _fetch_all_visits_locked()
    return _build_consolidated(visits_copy)


def _determine_benefit(number_of_visits: int) -> str:
    """Return the loyalty benefit description for a visit count."""

    if number_of_visits <= 0:
        return "Sem visitas registradas"
    if number_of_visits == 1:
        return (
          "Cliente nível 1 - primeiro abastecimento! Encante o cliente"
          "Explique o programa de fidelidade e ofereça um café espresso"
        )
    if 1 < number_of_visits <= 2:
        return (
          "Cliente nível 2 - segunda visita! Café espresso gratuito"
          "Relembre ao cliente que ele ganha vantagens vindo no posto"
          "MDT"
        )
    if 3 < number_of_visits <= 5:
        return (
          "Cliente nível 3 (3 a 5 visitas). Café espresso e pão"
          "de queijo gratuitos. Obrigado por nos prestigiar"
        )
    return (
        "Cliente nível 4 - fidelizado. Desconto de 15 cents por litro"
        "já foi aplicado na bomba. Capuccino e pão na chapa gratuitos"
    )

def _send_telegram_notification(plate: str, benefit: str) -> None:
    """Send a Telegram notification announcing a benefit update."""

    if not (TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID and TELEGRAM_API_URL):
        LOGGER.debug(
            "Skipping Telegram notification for plate %s because integration is disabled.",
            plate,
        )
        return

    message = (
        f"🚗 {plate}\n"
        f"{benefit}"
    )

    payload = {"chat_id": TELEGRAM_CHAT_ID, "text": message}

    try:
        response = requests.post(TELEGRAM_API_URL, json=payload, timeout=10)
        response.raise_for_status()
        LOGGER.info("Telegram notification sent for plate %s", plate)
    except Exception as exc:  # pragma: no cover - network errors are environment-specific
        LOGGER.warning(
            "Failed to send Telegram notification for plate %s: %s",
            plate,
            exc,
        )


def get_benefits_snapshot() -> List[Dict[str, str]]:
    """Return the benefits associated with each plate."""

    consolidated = get_consolidated_snapshot()
    benefits: List[Dict[str, str]] = []
    for record in consolidated:
        number_of_visits = int(record.get("number_of_visits", 0))
        benefits.append(
            {
                "plate": record["plate"],
                "last_visit": record["last_visit"],
                "benefit": _determine_benefit(number_of_visits),
            }
        )
    return benefits


def _current_timestamp(fallback: Optional[str]) -> str:
    """Return the provided timestamp or the current UTC time in ISO format."""

    if fallback:
        return fallback
    return datetime.now(timezone.utc).isoformat()


def _insert_visit_locked(plate: str, visit_date: str) -> None:
    """Persist a new visit for ``plate``. Caller must hold ``DB_LOCK``."""

    DB_CONNECTION.execute(
        "INSERT INTO visits (plate, visit_date) VALUES (?, ?)",
        (plate, visit_date),
    )
    DB_CONNECTION.commit()


def _process_car(
    car_index: int,
    candidates: List[Dict[str, Any]],
    visit_date: str,
    known_plates: set[str],
) -> Optional[Dict[str, Any]]:
    """Apply the CRM logic for a single car result.

    Returns a summary dict describing the performed action, or ``None`` if the
    car was ignored (e.g., no candidate met the score threshold).
    """

    LOGGER.info("Car %s received candidates: %s", car_index, candidates)

    valid_candidates = [
        candidate
        for candidate in candidates
        if candidate.get("plate") and candidate.get("score", 0) >= SCORE_THRESHOLD
    ]

    LOGGER.info(
        "Car %s valid candidates above threshold: %s",
        car_index,
        valid_candidates,
    )

    if not valid_candidates:
        LOGGER.info(
            "Car %s ignored because no candidates met the score threshold.",
            car_index,
        )
        return {
            "car_index": car_index,
            "action": "ignored",
            "reason": "no candidates above threshold",
        }

    # Check whether any candidate already exists in the database.
    existing_plate = next(
        (candidate["plate"] for candidate in valid_candidates if candidate["plate"] in known_plates),
        None,
    )

    if existing_plate:
        LOGGER.info(
            "Car %s matched existing plate %s. Recording visit for %s.",
            car_index,
            existing_plate,
            visit_date,
        )
        _insert_visit_locked(existing_plate, visit_date)
        return {
            "car_index": car_index,
            "action": "recorded_existing_plate",
            "plate": existing_plate,
        }

    # No known plate; create a new entry using the highest scoring candidate.
    best_candidate = max(valid_candidates, key=lambda candidate: candidate["score"])
    plate = best_candidate["plate"]
    LOGGER.info(
        "Car %s adding new plate %s with score %.3f.",
        car_index,
        plate,
        best_candidate["score"],
    )
    _insert_visit_locked(plate, visit_date)
    known_plates.add(plate)
    return {
        "car_index": car_index,
        "action": "recorded_new_plate",
        "plate": plate,
        "score": best_candidate["score"],
    }


def process_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Process the JSON payload and update the in-memory database."""

    LOGGER.info("Received payload: %s", payload)

    # ``server.py`` forwards the response from the ALPR service, but depending on
    # the deployment the service may wrap the results one level deeper (under an
    # ``api_response`` key). Support both shapes so we keep recording visits even
    # if the structure changes slightly.
    api_response = payload.get("api_response")
    if isinstance(api_response, dict) and isinstance(api_response.get("results"), list):
        results = api_response.get("results", [])
    else:
        results = payload.get("results", [])

    if not isinstance(results, list):
        LOGGER.warning(
            "Unexpected results payload shape. Expected list but received %s. Ignoring payload.",
            type(results).__name__,
        )
        results = []

    # Use the timestamp provided by the ALPR response if available, otherwise
    # fall back to the previous behaviour and use the current time.
    raw_timestamp = payload.get("timestamp")
    if not raw_timestamp and isinstance(api_response, dict):
        raw_timestamp = api_response.get("timestamp")
    visit_date = _current_timestamp(raw_timestamp)

    summaries: List[Dict[str, Any]] = []
    pending_notifications: List[tuple[str, str]] = []
    with DB_LOCK:
        cursor = DB_CONNECTION.execute("SELECT DISTINCT plate FROM visits")
        known_plates = {row["plate"] for row in cursor}
        counts_cursor = DB_CONNECTION.execute(
            "SELECT plate, COUNT(*) as visit_count FROM visits GROUP BY plate"
        )
        visit_counts = {row["plate"]: int(row["visit_count"]) for row in counts_cursor}

        for index, car in enumerate(results):
            LOGGER.info("Processing car %s with data: %s", index, car)
            summary = _process_car(
                car_index=index,
                candidates=car.get("candidates", []),
                visit_date=visit_date,
                known_plates=known_plates,
            )
            if summary:
                summaries.append(summary)
                plate = summary.get("plate")
                if plate:
                    previous_count = visit_counts.get(plate, 0)
                    new_count = previous_count + 1
                    visit_counts[plate] = new_count
                    benefit = _determine_benefit(new_count)
                    pending_notifications.append((plate, benefit))

        visits_snapshot = _fetch_all_visits_locked()
        total_entries = len(visits_snapshot)

    LOGGER.info(
        "Database after processing payload: %s",
        visits_snapshot,
    )

    for plate, benefit in pending_notifications:
        _send_telegram_notification(plate, benefit)

    recorded_visits = sum(1 for summary in summaries if "plate" in summary)
    return {
        "recorded_visits": recorded_visits,
        "total_entries": total_entries,
        "details": summaries,
    }


class CRMRequestHandler(BaseHTTPRequestHandler):
    """HTTP handler for the CRM server."""

    server_version = "CRMServer/1.0"

    def _send_json(
        self,
        payload: Dict[str, Any],
        status_code: int = 200,
        headers: Optional[Dict[str, str]] = None,
    ) -> None:
        response = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(response)))
        if headers:
            for header_name, header_value in headers.items():
                self.send_header(header_name, header_value)
        self.end_headers()
        self.wfile.write(response)

    def _send_file(self, path: Path, *, content_type: str) -> None:
        try:
            body = path.read_bytes()
        except FileNotFoundError:
            self.send_error(404, "File not found")
            return

        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_benefits(self, *, allow_cors: bool = False) -> None:
        benefits_snapshot = get_benefits_snapshot()
        response_headers = {"Access-Control-Allow-Origin": "*"} if allow_cors else None
        self._send_json({"benefits": benefits_snapshot}, headers=response_headers)

    def do_POST(self) -> None:  # noqa: N802 - required by BaseHTTPRequestHandler
        if self.path not in {"/", "/events"}:
            self.send_error(404, "Endpoint not found")
            return

        LOGGER.info("POST %s request received.", self.path)
        content_length = self.headers.get("Content-Length")
        if content_length is None:
            self.send_error(411, "Content-Length header required")
            return

        try:
            length = int(content_length)
        except ValueError:
            self.send_error(400, "Invalid Content-Length header")
            return

        body = self.rfile.read(length)
        try:
            payload = json.loads(body.decode("utf-8"))
        except json.JSONDecodeError as exc:
            self.send_error(400, f"Invalid JSON payload: {exc}")
            return

        if not isinstance(payload, dict):
            self.send_error(400, "JSON payload must be an object")
            return

        response_payload = process_payload(payload)
        LOGGER.info("POST %s response summary: %s", self.path, response_payload)
        self._send_json(response_payload, status_code=200)

    def do_GET(self) -> None:  # noqa: N802 - required by BaseHTTPRequestHandler
        if self.path in {"/", "/index.html", "/crm.html"}:
            LOGGER.info("GET %s requested. Serving CRM dashboard HTML.", self.path)
            self._send_file(CRM_HTML_PATH, content_type="text/html; charset=utf-8")
            return

        if self.path == "/visits":
            LOGGER.info("GET /visits requested. Returning current in-memory state.")
            visits_snapshot = get_visits_snapshot()
            self._send_json({"visits": visits_snapshot})
            return

        if self.path == "/consolidated":
            LOGGER.info("GET /consolidated requested. Returning aggregated state.")
            consolidated_snapshot = get_consolidated_snapshot()
            self._send_json({"consolidated": consolidated_snapshot})
            return

        if self.path == "/crm/benefits":
            LOGGER.info("GET /crm/benefits requested. Returning loyalty benefits with CORS headers.")
            self._send_benefits(allow_cors=True)
            return

        if self.path == "/benefits":
            LOGGER.info("GET /benefits requested. Returning loyalty benefits.")
            self._send_benefits()
            return

        if self.path == "/debug/memory":
            LOGGER.info("GET /debug/memory requested. Returning debug snapshot.")
            visits_snapshot = get_visits_snapshot()
            response = {
                "total_entries": len(visits_snapshot),
                "visits": visits_snapshot,
            }
            self._send_json(response)
            return

        self.send_error(404, "Endpoint not found")

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        """Log to stdout with the default behaviour."""

        super().log_message(format, *args)


def run_server() -> None:
    """Run the CRM HTTP server."""

    server_address = ("", PORT)
    with ThreadingHTTPServer(server_address, CRMRequestHandler) as httpd:
        print(f"✅ CRM server listening on http://localhost:{PORT}")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n👋 CRM server shutting down...")


if __name__ == "__main__":
    run_server()
