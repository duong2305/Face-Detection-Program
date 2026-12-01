"""Face detection (YuNet) + face embedding (SFace) built on OpenCV's DNN module.

There's no slow "training" step: each face becomes a 128-number fingerprint
(embedding). Recognition = comparing fingerprints with cosine similarity.
"""
import threading
import urllib.request

import cv2
import numpy as np

from . import config

try:  # silence OpenCV's DNN backend warnings
    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
except AttributeError:
    pass

_MODELS = [(config.DETECTOR_MODEL, config.DETECTOR_URL),
           (config.RECOGNIZER_MODEL, config.RECOGNIZER_URL)]


def models_present() -> bool:
    return all(p.exists() and p.stat().st_size > 0 for p, _ in _MODELS)


def ensure_models(progress=None):
    """Download missing models. `progress(text)` is called with status text."""
    config.MODELS_DIR.mkdir(parents=True, exist_ok=True)
    for path, url in _MODELS:
        if path.exists() and path.stat().st_size > 0:
            continue
        (progress or print)(f"Downloading {path.name} ...")
        tmp = path.with_suffix(".part")
        urllib.request.urlretrieve(url, tmp)
        tmp.replace(path)


class FaceEngine:
    """Thread-safe: the camera thread and photo workers can share one engine."""

    def __init__(self):
        ensure_models()
        self._lock = threading.Lock()
        self.detector = cv2.FaceDetectorYN.create(
            str(config.DETECTOR_MODEL), "", (320, 320),
            config.DETECTION_SCORE, 0.3, 5000)
        self.recognizer = cv2.FaceRecognizerSF.create(str(config.RECOGNIZER_MODEL), "")

    def detect(self, image) -> np.ndarray:
        """Return an (N, 15) array: x, y, w, h, 5 landmarks (x,y), score."""
        h, w = image.shape[:2]
        with self._lock:
            self.detector.setScoreThreshold(config.DETECTION_SCORE)
            self.detector.setInputSize((w, h))
            _, faces = self.detector.detect(image)
        return np.empty((0, 15), np.float32) if faces is None else faces

    @staticmethod
    def largest(faces):
        return faces[np.argmax(faces[:, 2] * faces[:, 3])] if len(faces) else None

    def align(self, image, face) -> np.ndarray:
        """112x112 aligned face crop (what the recognizer actually sees)."""
        with self._lock:
            return self.recognizer.alignCrop(image, face)

    def embed_aligned(self, aligned) -> np.ndarray:
        with self._lock:
            feat = self.recognizer.feature(aligned).flatten().astype(np.float32)
        return feat / (np.linalg.norm(feat) + 1e-10)

    def embed(self, image, face) -> np.ndarray:
        return self.embed_aligned(self.align(image, face))


def draw_face(frame, face, label=None, color=(0, 200, 0)):
    """Corner-bracket box with a label pill above it."""
    x, y, w, h = map(int, face[:4])
    c = max(12, min(w, h) // 5)
    for (px, py), (dx, dy) in [((x, y), (1, 1)), ((x + w, y), (-1, 1)),
                               ((x, y + h), (1, -1)), ((x + w, y + h), (-1, -1))]:
        cv2.line(frame, (px, py), (px + dx * c, py), color, 3, cv2.LINE_AA)
        cv2.line(frame, (px, py), (px, py + dy * c), color, 3, cv2.LINE_AA)
    cv2.rectangle(frame, (x, y), (x + w, y + h), color, 1, cv2.LINE_AA)
    if label:
        font, scale = cv2.FONT_HERSHEY_SIMPLEX, 0.55
        (tw, th), _ = cv2.getTextSize(label, font, scale, 1)
        top = max(0, y - th - 14)
        cv2.rectangle(frame, (x, top), (x + tw + 14, top + th + 10), color, -1)
        cv2.putText(frame, label, (x + 7, top + th + 4), font, scale,
                    (255, 255, 255), 1, cv2.LINE_AA)
