# ALPR Demo Application

This project is a lightweight demo that showcases how to integrate the [Plate Recognizer](https://platerecognizer.com/) Automatic License Plate Recognition (ALPR) API with a small web UI. The application lets you either pick a random sample image from the `images/` directory or upload your own picture and then displays the annotated results returned by the API.

> **Note:** You must provide a valid `PLATEREC_TOKEN` environment variable for the backend to communicate with the Plate Recognizer service.

## Features

- 🔀 Fetch a random sample image that is processed server-side.
- ⬆️ Upload a custom image for live plate recognition.
- 🖼️ Automatically draws bounding boxes and candidate plate text on top of the processed image.
- 🔍 Built-in magnifier to inspect the annotated image in detail.
- 📄 Displays the full JSON response returned by the ALPR API.

## Project Structure

```
.
├── images/          # Sample images used for the random picker feature
├── output/          # Generated annotated images (created at runtime)
├── index.html       # Front-end markup
├── style.css        # Layout and magnifier styling
├── script.js        # Browser logic (fetch, upload, magnifier)
└── server.py        # Simple HTTP server + Plate Recognizer integration
```

## Requirements

- Python 3.9+
- A valid Plate Recognizer API token (set through the `PLATEREC_TOKEN` environment variable)
- Recommended Python packages (install via `pip`):
  - `requests`
  - `Pillow`

You can install the dependencies with:

```bash
pip install -r requirements.txt
```

If the project does not include a `requirements.txt` file, install the packages manually:

```bash
pip install requests pillow
```

## Running the Application

1. Export your Plate Recognizer token so the backend can authenticate with the API:
   ```bash
   export PLATEREC_TOKEN="your_api_token_here"
   ```

2. Start the bundled HTTP server (serves both the API endpoints and the static assets on port `9999`):
   ```bash
   python server.py
   ```

3. Open `http://localhost:9999` in your browser and load `index.html`. All fetch requests are relative to the same origin, so no additional proxying or second server is required.

## Testing the API with `curl`

Once `server.py` is running locally on port `9999`, you can exercise both endpoints straight from the command line:

1. **Process a random (aleatory) sample image** – the backend will pick any file under `images/` and return the annotated response from Plate Recognizer. This is useful to ensure the end-to-end integration works without providing your own image.

   ```bash
   curl http://localhost:9999/get_data
   ```

   The server responds with a JSON body containing the relative URL of the annotated output image (`image_url`) and the raw API payload (`api_response`).

2. **Process one of your local photos** – post a file using multipart form data. Replace `/path/to/local.jpg` with the image you want to analyze (it can be a file inside or outside the repository).

   ```bash
   curl -X POST \
     -F "image=@/path/to/local.jpg" \
     http://localhost:9999/process
   ```

   The handler saves the upload, forwards it to Plate Recognizer, and returns the same JSON schema as the random endpoint. Annotated outputs are saved under `output/` and the CRM webhook is notified if reachable.

Remember that both flows require a valid `PLATEREC_TOKEN`; without it the server refuses to start.

## How It Works

1. **Random sample flow** (`GET /get_data`)
   - The server selects a random file from `images/`.
   - The image is sent to the Plate Recognizer API.
   - The response JSON is used to annotate the image, which is saved in `output/`.
   - The frontend receives the annotated image URL and the raw JSON response and displays both.

2. **Upload flow** (`POST /process`)
   - The frontend posts your selected image via `multipart/form-data`.
   - The server stores the upload temporarily in `output/`, forwards it to the API, and annotates the result.
   - As above, it returns the annotated image path and JSON payload to the browser.

## Development Tips

- When adding your own images for testing, place them inside the `images/` folder.
- Annotated files accumulate inside `output/`; feel free to clean it periodically.
- The backend tries to load a truetype font for the overlays. If none is found, it falls back to the default Pillow bitmap font, producing a warning in the console.
- The frontend magnifier recalculates dimensions on image load, scroll, and resize events. If you change the layout drastically, review the logic inside `script.js`.

## Troubleshooting

- **`RuntimeError: Missing environment variable PLATEREC_TOKEN`** – Ensure the token is exported before starting `server.py`.
- **Font warning** – Install a truetype font (e.g., DejaVu Sans) or update the `font_paths` list in `server.py` so Pillow can render overlay text cleanly.
- **CORS issues** – When serving the frontend from a different origin, configure CORS headers or proxy the API endpoints so the browser can reach them without cross-origin errors.

## License

This project is provided as-is for demonstration purposes. Refer to the Plate Recognizer terms for API usage guidelines.
