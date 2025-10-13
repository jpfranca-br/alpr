# MDT - Proof of Concept for ALPR + CRM

This project is the practical implementation of the capstone project for my Master in Digital Transformation program at PUC-Rio.

## Marketing Overview

The ALPR Demo Application is a turnkey showcase for Automatic License Plate Recognition. In a single download you get a polished user experience that highlights how retailers, mobility companies, or innovation teams can welcome drivers, recognize loyal customers, and delight them with personalized perks. Launch the demo in minutes, walk stakeholders through interactive scenarios, and demonstrate how camera captures, instant recognition, and loyalty automation come together to create memorable touchpoints.

### Feature Highlights

- 🔀 **Random sample** – wow audiences instantly by cycling through curated sample plates and showing how recognition works out of the box.
- ⬆️ **Manual upload** – drop in any photo from your portfolio to prove the model’s accuracy on real-world imagery.
- 📸 **Camera capture** – stream live from supported cameras, switch lenses, toggle the torch, and snap frames to simulate drive-through lanes.
- 🖼️ **Annotated preview** – share the excitement of bounding boxes and JSON payloads rendered side-by-side for transparent results.

### CRM Companion Spotlight (`crm/index.html` + `crm/crm.py`)

- 📈 **Visit tracking** – celebrate repeat visitors by logging every sighting and surfacing their journey.
- 🎁 **Benefit tiering** – turn plate detections into loyalty tiers and talk through value-packed reward ladders (see [CRM benefit logic](#crm-benefit-logic)).
- 🌐 **Public dashboard** – keep stakeholders engaged with a live-updating perks board powered by `/crm/benefits`.

> **Note:** You must provide a valid `PLATEREC_TOKEN` environment variable for the backend to communicate with the Plate Recognizer service.

### index.html interface
<img width="800" alt="index.html interface" src="https://github.com/user-attachments/assets/55529328-6899-4a0e-b807-d483d508b94a" />

### crm/index.html interface
<img width="800" alt="crm/index.html interface" src="https://github.com/user-attachments/assets/6fdaa6bd-6893-455b-a341-c51dcb1a325b" />

### telegram messages
<img width="424" height="514" alt="image" src="https://github.com/user-attachments/assets/0494ed34-a7f9-4b2a-a972-f3d87a769f5d" />







## Technical Reference

### Installation

Clone the repository and run the automated setup script (requires `sudo` and an `apt`-based Linux distribution):

```bash
git clone https://github.com/jpfranca-br/alpr.git
cd alpr
sudo ./setup.sh
```

The script will:

1. Install the required system packages (`python3`, `python3-venv`, `python3-pip`, and `nano`) using `apt` when they are missing.
2. Create a Python virtual environment in `.venv/` and install the dependencies from `requirements.txt`.
3. Prompt you to edit `.env` in `nano` so you can provide your `PLATEREC_TOKEN` (and any optional variables).
4. Register and start the `capture`, `alpr`, and `crm` services with `systemd` so the demo runs automatically on boot.

You can re-run the script at any time to recreate services or update dependencies; it is safe to execute multiple times.

### Project Structure

```
.
├── capture/
│   ├── capture.py   # Serves the UI on port 9998 and forwards images to the ALPR backend
│   ├── images/      # Sample images used by the random picker feature
│   ├── index.html   # Main front-end markup (random/upload/camera workflows)
│   ├── script.js    # Browser logic (fetch, upload, magnifier, camera helpers)
│   └── style.css    # Layout and camera modal styling
├── alpr/
│   ├── alpr.py      # ALPR microservice that talks to Plate Recognizer (port 9999)
│   └── output/      # Generated annotated images (created at runtime)
└── crm/
    ├── index.html   # CRM benefits dashboard (static page)
    └── crm.py       # Optional CRM webhook receiver + SQLite persistence + Telegram alerts
```

### Requirements

- Python 3.9+
- A valid Plate Recognizer API token (set through the `PLATEREC_TOKEN` environment variable)
- Recommended Python packages (install via `pip`):
  - `requests`
  - `Pillow`

### Running the Application

1. Load the environment variables you saved in `.env` (for example, `set -a; source .env; set +a`).

2. Start the ALPR backend (port `9999`) which communicates with Plate Recognizer:
   ```bash
   python alpr/alpr.py
   ```

3. In a new terminal, launch the capture service (port `9998`) that serves the web UI and forwards images to the ALPR backend:
   ```bash
   python capture/capture.py
   ```

4. Open `http://localhost:9998` in your browser. The capture service provides random image selection, file uploads, and the camera workflow, forwarding everything to the ALPR backend and displaying the annotated results inline. The camera modal will request permission the first time you use it.

#### CRM dashboard

If you want to explore the CRM workflow locally:

1. Start the CRM server in a separate terminal:
   ```bash
   python crm/crm.py
   ```
   It listens on `http://localhost:10000`, automatically creates `crm/crm.db`, and can optionally send Telegram updates when loyalty tiers change.
2. Keep `alpr/alpr.py` running so it can forward webhook notifications to the CRM after each recognition.
3. Visit `http://localhost:10000/` (served directly by `crm/crm.py`) or open `crm/index.html` from any other static host to view the benefits dashboard. It fetches data directly from the CRM service's `/crm/benefits` endpoint, so make sure the page knows where your CRM instance lives by setting `window.CRM_BASE_URL` (for example with an inline script) or adding a `<meta name="crm-base-url" content="http://localhost:10000">` tag when running everything locally. When no explicit value is provided the page falls back to `http(s)://<current-host>:10000`, which lets you load the dashboard from another machine without editing the HTML as long as the CRM service is reachable on that host and port.

   > `alpr/alpr.py` no longer exposes a `/crm/benefits` proxy. The CRM microservice (`crm/crm.py`) is the single source of truth for loyalty data, serves the dashboard at `/`, `/index.html`, and `/crm.html`, and the page talks to it directly.

### Testing the API with `curl`

Once `alpr/alpr.py` is running locally on port `9999`, you can exercise the backend directly from the command line:

1. **Process one of your local photos (ALPR backend)** – post a file using multipart form data. Replace `/path/to/local.jpg` with the image you want to analyze (it can be a file inside or outside the repository).

   ```bash
   curl -X POST \
     -F "image=@/path/to/local.jpg" \
     http://localhost:9999/process
   ```

   The handler forwards the upload to Plate Recognizer and returns a JSON payload containing `image_base64` (a data URL with the annotated JPEG) and `api_response` (the raw API output). Annotated images are persisted under `alpr/output/`, and the CRM webhook is notified if reachable.

If you want to interact with the capture service instead (port `9998`), make sure `capture/capture.py` is running and use the endpoints below:

2. **Request a random sample image** – the capture service selects a file from `capture/images/`, sends it to the ALPR backend, and returns the annotated response.

   ```bash
   curl http://localhost:9998/api/random
   ```

3. **Upload your own photo and log it with the CRM service** – mirrors the browser workflow while keeping the file system private, then hands the payload to the CRM integration listening on port `9999`.

   ```bash
   curl -X POST \
     -F "image=@/path/to/local.jpg" \
     http://localhost:9999/api/process
   ```

   The JSON shape matches the direct backend call (`image_base64` + `api_response`) and, because it targets the CRM service, the visit is registered immediately.

Remember that both flows require a valid `PLATEREC_TOKEN`; without it the server refuses to start.

### Installing systemd services

`setup.sh` takes care of service installation automatically, but you can also control the behavior with environment variables:

```bash
sudo SERVICE_USER=deploy PYTHON_BIN=/opt/alpr-venv/bin/python ENV_FILE=/etc/alpr.env ./setup.sh
```

- `SERVICE_USER` – Unix user that will run the services (defaults to the invoking `sudo` user).
- `PYTHON_BIN` – Custom Python interpreter to use for the services. When omitted the script manages `.venv/bin/python` for you.
- `ENV_FILE` – Path to the environment file loaded by the services (defaults to `<repo>/.env`).

Running the script rewrites and enables the `capture.service`, `alpr.service`, and `crm.service` units using the values above and reloads `systemd` so changes take effect immediately.

### CRM benefit logic

The CRM server applies a loyalty program whenever it receives recognition results from `alpr/alpr.py`:

1. Ignore candidate plates whose confidence score is below **0.7**.
2. If any remaining candidate already exists in the SQLite database, append a new visit record for that plate using the provided timestamp (or current UTC time).
3. Otherwise, create a new visit for the highest-scoring candidate.
4. Aggregate visits per plate and map the total count to a benefit tier:
   - 1 visit → Introduce the loyalty program.
   - 2–3 visits → Free espresso.
   - 4–10 visits → Free espresso + pão de queijo.
   - 11+ visits → Pump discount + espresso + pão de queijo.

You can inspect the raw data via the auxiliary endpoints exposed by `crm/crm.py`:

- `GET /visits` – chronological list of visit entries.
- `GET /consolidated` – aggregated totals per plate.
- `GET /crm/benefits` – same consolidated data plus the loyalty tier (with permissive CORS, used by `crm/index.html`).
- `GET /benefits` – benefits endpoint without CORS headers (useful for same-origin clients).
- `GET /debug/memory` – lightweight diagnostic snapshot of the in-memory visit cache.

### Environment variables

- `PLATEREC_TOKEN` (**required**) – Plate Recognizer API token used by `alpr/alpr.py`. Without it the HTTP server refuses to start.
- `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` (optional) – enable Telegram notifications for new CRM benefit tiers when both are provided to `crm/crm.py`.
- Optional: define these variables in a `.env` file and export them before launching, or inject them in the shell/CI environment. Other configuration values (ports, CRM URL) can be changed directly in `alpr/alpr.py` or `crm/crm.py` if needed.

### Accessible web components

- `index.html` – main ALPR workflow. Provides random image selection, file upload, camera capture, and displays the annotated result alongside the raw JSON returned by the API.
- `crm/index.html` – CRM loyalty dashboard. Periodically polls the CRM server's `/crm/benefits` endpoint (configurable through `window.CRM_BASE_URL` or a `crm-base-url` meta tag) and renders the table of plates, last visit dates, and earned perks.

### Component interaction diagram

```
┌─────────────┐      static assets + UI        ┌────────────────────┐
│  Web browser│◀──────────────────────────────▶│ capture/capture.py │
└──────┬──────┘    /api/random, /api/process   │     (port 9998)    │
       │                                       └─────────┬──────────┘
       │                                               uploads image bytes
       ▼                                                       ▼
                                  ┌────────────────────────────────────────┐
                                  │            alpr/alpr.py (9999)         │
                                  │  Annotates + returns base64 + notifies │
                                  └───────────────┬────────────────────────┘
                                                  │ webhook JSON
                                                  ▼
                                  ┌────────────────────────────────────────┐
                                  │           crm/crm.py (10000)           │
                                  └────────────────────────────────────────┘
```

### How It Works

1. **Random sample flow** (`GET /get_data`)
   - The server selects a random file from `images/`.
   - The image is sent to the Plate Recognizer API.
   - The response JSON is used to annotate the image, which is saved in `output/`.
   - The frontend receives the annotated image URL and the raw JSON response and displays both.

2. **Upload flow** (`POST /process`)
   - The frontend posts your selected image via `multipart/form-data`.
   - The server stores the upload temporarily in `output/`, forwards it to the API, and annotates the result.
   - As above, it returns the annotated image path and JSON payload to the browser.

### Development Tips

- When adding your own images for testing, place them inside the `images/` folder.
- Annotated files accumulate inside `output/`; feel free to clean it periodically.
- The backend tries to load a truetype font for the overlays. If none is found, it falls back to the default Pillow bitmap font, producing a warning in the console.
- The frontend magnifier recalculates dimensions on image load, scroll, and resize events. If you change the layout drastically, review the logic inside `script.js`.

### Troubleshooting

- **`RuntimeError: Missing environment variable PLATEREC_TOKEN`** – Ensure the token is exported before starting `alpr/alpr.py`.
- **Font warning** – Install a truetype font (e.g., DejaVu Sans) or update the `font_paths` list in `alpr/alpr.py` so Pillow can render overlay text cleanly.
- **CORS issues** – When serving the frontend from a different origin, configure CORS headers or proxy the API endpoints so the browser can reach them without cross-origin errors.

### License

This project is provided as-is for demonstration purposes. Refer to the Plate Recognizer terms for API usage guidelines.
