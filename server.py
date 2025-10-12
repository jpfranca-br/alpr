import http.server
import socketserver
import os
import random
import json
import requests
import time
import cgi
from PIL import Image, ImageDraw, ImageFont
import os

# --- Configuration ---
PORT = 9999
IMAGE_DIR = 'images'
OUTPUT_DIR = 'output'
API_TOKEN = os.getenv("PLATEREC_TOKEN","")
API_URL = 'https://api.platerecognizer.com/v1/plate-reader/'
CRM_URL = 'http://localhost:10000/'

if not API_TOKEN:
    raise RuntimeError("❌ Missing environment variable PLATEREC_TOKEN")

# Ensure the output directory exists
os.makedirs(OUTPUT_DIR, exist_ok=True)

# --- Font Loading ---
FONT_SIZE = 30
try:
    font_paths = [
        "arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "C:/Windows/Fonts/Arial.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
    ]
    font_path = next((path for path in font_paths if os.path.exists(path)), None)
    if font_path:
        font = ImageFont.truetype(font_path, size=FONT_SIZE)
        print(f"✅ Font loaded from {font_path}")
    else:
        font = ImageFont.load_default()
        print("⚠️  Warning: System font not found. Using default bitmap font.")
except Exception as e:
    print(f"⚠️  Warning: Could not load font, using default. Error: {e}")
    font = ImageFont.load_default()

def call_plate_api(image_path: str) -> dict:
    with open(image_path, 'rb') as fp:
        response = requests.post(
            API_URL,
            files=dict(upload=fp),
            data=dict(regions='br'),
            headers={'Authorization': f'Token {API_TOKEN}'}
        )
        response.raise_for_status()
        return response.json()

def draw_annotations(image_path: str, api_data: dict) -> str:
    with Image.open(image_path).convert("RGBA") as img:
        draw = ImageDraw.Draw(img)
        for result in api_data.get('results', []):
            # Vehicle box (blue, behind)
            if 'vehicle' in result and 'box' in result['vehicle']:
                box = result['vehicle']['box']
                shape = [(box['xmin'], box['ymin']), (box['xmax'], box['ymax'])]
                draw.rectangle(shape, outline="blue", width=5)

            # Plate box (red) + candidates text
            if 'box' in result:
                box = result['box']
                xmin = max(0, box['xmin'] - 5)
                ymin = max(0, box['ymin'] - 5)
                xmax = min(img.width - 1, box['xmax'] + 5)
                ymax = min(img.height - 1, box['ymax'] + 5)
                shape = [(xmin, ymin), (xmax, ymax)]
                draw.rectangle(shape, outline="red", width=5)

                text_y = ymax + 5
                for candidate in result.get('candidates', []):
                    plate = candidate.get('plate', 'N/A')
                    score = candidate.get('score', 0)
                    text = f"{plate} - {score:.3f}"
                    text_bbox = draw.textbbox((xmin, text_y), text, font=font)
                    draw.rectangle(text_bbox, fill=(0, 0, 0, 128))
                    draw.text((xmin, text_y), text, font=font, fill="red")
                    text_y += FONT_SIZE + 4

        epoch_time = int(time.time())
        base_name = os.path.basename(image_path)
        safe_original_name = "".join(c for c in base_name if c.isalnum() or c in ('.', '_')).rstrip()
        new_filename = f"{epoch_time}_{safe_original_name.rsplit('.', 1)[0]}.jpg"
        output_path = os.path.join(OUTPUT_DIR, new_filename)
        img.convert("RGB").save(output_path, "JPEG")
        return output_path

def process_image(image_path: str) -> dict:
    api_data = call_plate_api(image_path)
    output_path = draw_annotations(image_path, api_data)
    payload = {
        "image_url": f"/{output_path}",
        "api_response": api_data
    }
    notify_crm(payload)
    return payload


def notify_crm(payload: dict) -> None:
    try:
        response = requests.post(CRM_URL, json=payload, timeout=5)
        response.raise_for_status()
        print(f"✅ CRM notified at {CRM_URL} (status {response.status_code})")
    except Exception as exc:
        print(f"⚠️  Warning: Failed to notify CRM at {CRM_URL}: {exc}")

class MyHandler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/get_data':
            try:
                # Pick a random (aleatory) image from IMAGE_DIR
                image_files = [f for f in os.listdir(IMAGE_DIR) if os.path.isfile(os.path.join(IMAGE_DIR, f))]
                if not image_files:
                    self.send_error(404, "No images found in images/ directory")
                    return
                random_image_name = random.choice(image_files)
                image_path = os.path.join(IMAGE_DIR, random_image_name)

                payload = process_image(image_path)

                self.send_response(200)
                self.send_header('Content-type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps(payload).encode('utf-8'))
            except Exception as e:
                self.send_error(500, f"Server error (GET /get_data): {e}")
            return

        if self.path == '/crm/benefits':
            try:
                benefits_url = f"{CRM_URL.rstrip('/')}/benefits"
                response = requests.get(benefits_url, timeout=5)
                response.raise_for_status()
                data = response.json()

                self.send_response(200)
                self.send_header('Content-type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps(data).encode('utf-8'))
            except Exception as e:
                self.send_error(502, f"Server error (GET /crm/benefits): {e}")
            return

        return http.server.SimpleHTTPRequestHandler.do_GET(self)

    def do_POST(self):
        if self.path == '/process':
            try:
                ctype, pdict = cgi.parse_header(self.headers.get('content-type', ''))
                if ctype != 'multipart/form-data':
                    self.send_error(400, "Expected multipart/form-data")
                    return

                # parse multipart body
                pdict['boundary'] = bytes(pdict['boundary'], "utf-8")
                pdict['CONTENT-LENGTH'] = int(self.headers.get('content-length', 0))
                fields = cgi.parse_multipart(self.rfile, pdict)

                if 'image' not in fields or not fields['image']:
                    self.send_error(400, "No file part named 'image' found")
                    return

                file_bytes = fields['image'][0]
                # Persist uploaded image to a temp file for processing
                epoch_time = int(time.time())
                temp_name = f"upload_{epoch_time}.jpg"
                temp_path = os.path.join(OUTPUT_DIR, temp_name)
                with open(temp_path, 'wb') as f:
                    f.write(file_bytes)

                payload = process_image(temp_path)

                self.send_response(200)
                self.send_header('Content-type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps(payload).encode('utf-8'))
            except Exception as e:
                self.send_error(500, f"Server error (POST /process): {e}")
            return

        self.send_error(404, "Not Found")


class ReusableTCPServer(socketserver.TCPServer):
    allow_reuse_address = True


# --- Start the Server ---
httpd = ReusableTCPServer(("", PORT), MyHandler)
try:
    print(f"✅ Server started at http://localhost:{PORT}")
    httpd.serve_forever()
except KeyboardInterrupt:
    print("\n⚠️  Server shutdown requested by user. Closing...")
finally:
    httpd.shutdown()
    httpd.server_close()
