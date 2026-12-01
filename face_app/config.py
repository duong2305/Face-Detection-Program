"""Central settings for the face app.

Values below are the defaults. The app's Settings page saves overrides to
data/settings.json, which is loaded at import time. Always read settings as
`config.NAME` at call time (not as default arguments) so changes apply live.
"""
import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = BASE_DIR / "models"
DATA_DIR = BASE_DIR / "data" / "faces"
SETTINGS_FILE = BASE_DIR / "data" / "settings.json"

# Pretrained ONNX models from the official OpenCV model zoo.
_ZOO = "https://github.com/opencv/opencv_zoo/raw/main/models"
DETECTOR_MODEL = MODELS_DIR / "face_detection_yunet_2023mar.onnx"
DETECTOR_URL = f"{_ZOO}/face_detection_yunet/{DETECTOR_MODEL.name}"
RECOGNIZER_MODEL = MODELS_DIR / "face_recognition_sface_2021dec.onnx"
RECOGNIZER_URL = f"{_ZOO}/face_recognition_sface/{RECOGNIZER_MODEL.name}"

# ---- User-editable settings (defaults) -------------------------------------

# Detection: minimum confidence for something to count as a face (0..1).
DETECTION_SCORE = 0.8

# Recognition: cosine similarity needed to call two faces the same person.
# SFace's reference value is 0.363; higher = stricter (fewer false matches,
# more "Unknown"). Use something like 0.5 before trusting it to unlock things.
MATCH_THRESHOLD = 0.40

# Camera
CAMERA_INDEX = 0
MIRROR_CAMERA = True       # show the camera like a mirror
LIVE_SAMPLES = 20          # samples captured during live training
CAPTURE_INTERVAL = 0.35    # seconds between live samples

# Face checks (App Lock, "Verify to edit", main.py verify):
# consecutive matching frames required, and how long to look for a match.
# The timeout only starts counting once the camera delivers its first picture.
VERIFY_FRAMES = 5
VERIFY_TIMEOUT = 20.0
# How long to wait for the camera to start before giving up (not user-editable).
CAMERA_START_TIMEOUT = 15.0

# Large photos are shrunk to this longest side before detection (speed).
MAX_IMAGE_SIDE = 1280

EDITABLE = ["DETECTION_SCORE", "MATCH_THRESHOLD", "CAMERA_INDEX", "MIRROR_CAMERA",
            "LIVE_SAMPLES", "CAPTURE_INTERVAL", "VERIFY_FRAMES", "VERIFY_TIMEOUT"]
DEFAULTS = {k: globals()[k] for k in EDITABLE}


def current() -> dict:
    return {k: globals()[k] for k in EDITABLE}


def apply(values: dict):
    """Update settings in memory (type-checked against the defaults)."""
    for key, value in values.items():
        if key in DEFAULTS:
            globals()[key] = type(DEFAULTS[key])(value)


def load():
    try:
        apply(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        pass


def save(values: dict | None = None):
    if values:
        apply(values)
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(current(), indent=2), encoding="utf-8")


load()
