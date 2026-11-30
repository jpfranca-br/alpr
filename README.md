# MDT - Proof of Concept for ALPR + CRM

This project is the practical implementation of the capstone project for my Master in Digital Transformation program at PUC-Rio.

## TL;DR

- **What it is:** a license-plate recognition + CRM demo. It reads plates from a photo or a live camera, logs each visit, shows loyalty benefits on a dashboard and can send Telegram alerts.
- **You need:** Ubuntu/Debian and a [Plate Recognizer](https://platerecognizer.com/) API token.
- **Install** (creates three systemd services):
  ```bash
  git clone https://github.com/jpfranca-br/alpr.git && cd alpr
  sudo ./setup.sh        # asks you to put PLATEREC_TOKEN in .env
  ```
- **Use:** open `http://<host>:9998` for capture (random sample, upload or camera) and `http://<host>:10000` for the CRM dashboard.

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

### capture interface
<img width="800" alt="index.html interface" src="https://github.com/user-attachments/assets/55529328-6899-4a0e-b807-d483d508b94a" />

### crm interface
<img width="800" alt="crm/index.html interface" src="https://github.com/user-attachments/assets/6fdaa6bd-6893-455b-a341-c51dcb1a325b" />

### telegram notifications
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
3. Prompt you to edit `.env` so you can provide your `PLATEREC_TOKEN` (and any optional variables). The services automatically load this file through `EnvironmentFile` and do **not** require manual exporting of variables.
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
    └── crm.py       # CRM webhook receiver + SQLite persistence + Telegram alerts
```

### Requirements

- Python 3.9+
- A valid Plate Recognizer API token (set through the `PLATEREC_TOKEN` environment variable)
- Recommended Python packages (installed automatically by the setup script):
  - `requests`
  - `Pillow`

### Running the Application

The setup script provisions three `systemd` services that remain active in the background:

| Service | Port  | Description |
| ------- | ----- | ----------- |
| `alpr`  | 9999  | ALPR backend that communicates with Plate Recognizer and dispatches CRM webhooks. |
| `capture` | 9998 | Web UI that offers random samples, manual uploads, and live camera capture. |
| `crm`   | 10000 | Loyalty dashboard API and notification service. |

Use `systemctl status <service>` to verify they are running. Example:

```bash
sudo systemctl status alpr capture crm
```

The services automatically read environment variables from `.env`. Update the file whenever you need to change credentials, then restart the services:

```bash
sudo systemctl restart alpr capture crm
```

Once the services are up:

1. Navigate to `http://<host>:9998` to explore the capture experience. The page forwards every interaction to the ALPR backend and displays the annotated response inline.
2. Visit `http://<host>:10000/` to open the CRM dashboard served directly by the CRM microservice. The dashboard fetches data from `/crm/benefits` on the same host.
3. Enable camera permissions in the browser to try the live capture workflow.

### Testing the API with `curl`

Even though the services run under `systemd`, you can still exercise their HTTP endpoints directly:

1. **Process one of your local photos (ALPR backend)** – post a file using multipart form data. Replace `/path/to/local.jpg` with the image you want to analyze (it can be a file inside or outside the repository).

   ```bash
   curl -X POST \
     -F "image=@/path/to/local.jpg" \
     http://localhost:9999/process
   ```

   The handler forwards the upload to Plate Recognizer and returns a JSON payload containing `image_base64` (a data URL with the annotated JPEG) and `api_response` (the raw API output). Annotated images are persisted under `alpr/output/`, and the CRM webhook is notified if reachable.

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

Remember that all flows require a valid `PLATEREC_TOKEN`; without it the servers refuse to start.

### Installing systemd services manually

`setup.sh` takes care of service installation automatically, but you can also control the behavior with environment variables:

```bash
sudo SERVICE_USER=deploy PYTHON_BIN=/opt/alpr-venv/bin/python ENV_FILE=/etc/alpr.env ./setup.sh
```

- `SERVICE_USER` – Unix user that will run the services (defaults to the invoking `sudo` user).
- `PYTHON_BIN` – Custom Python interpreter to use for the services. When omitted the script manages `.venv/bin/python` for you.
- `ENV_FILE` – Path to the environment file loaded by the services (defaults to `<repo>/.env`).

## CRM Benefit Logic

The CRM stores every sighting in `crm/crm.db` and derives benefits through the `_determine_benefit` helper in [`crm/crm.py`](crm/crm.py). The default implementation emits Portuguese guidance for:

- the very first visit ("Primeira visita! ..."),
- a quick return visit within the first two detections,
- repeat customers with several recent visits, and
- highly engaged drivers who have accumulated many check-ins.

Tweak the messages or thresholds inside `_determine_benefit` to reflect your own loyalty program. Telegram notifications fire whenever a driver crosses into a new tier and the relevant bot tokens are present in `.env`.

## Troubleshooting

- **Services fail to start** – run `sudo journalctl -u alpr -u capture -u crm -f` to tail the logs and inspect errors.
- **Missing Plate Recognizer token** – edit `.env`, set `PLATEREC_TOKEN`, and restart the services.
- **Firewall issues** – ensure ports 9998, 9999, and 10000 are reachable from the devices you want to demo on.

