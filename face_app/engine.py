"""Face detection (YuNet) + face embedding (SFace) built on OpenCV's DNN module.

There's no slow "training" step: each face becomes a 128-number fingerprint
(embedding). Recognition = comparing fingerprints with cosine similarity.
"""
import urllib.request

import cv2
import numpy as np

from . import config

try:  # silence OpenCV's DNN backend warnings
    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
except AttributeError:
    pass


def ensure_models():
    config.MODELS_DIR.mkdir(parents=True, exist_ok=True)
    for path, url in [(config.DETECTOR_MODEL, config.DETECTOR_URL),
                      (config.RECOGNIZER_MODEL, config.RECOGNIZER_URL)]:
        if path.exists() and path.stat().st_size > 0:
            continue
        print(f"Downloading {path.name} ...")
        tmp = path.with_suffix(".part")
        urllib.request.urlretrieve(url, tmp)
        tmp.replace(path)


class FaceEngine:
    def __init__(self):
        ensure_models()
        self.detector = cv2.FaceDetectorYN.create(
            str(config.DETECTOR_MODEL), "", (320, 320),
            config.DETECTION_SCORE, 0.3, 5000)
        self.recognizer = cv2.FaceRecognizerSF.create(str(config.RECOGNIZER_MODEL), "")

    def detect(self, image) -> np.ndarray:
        """Return an (N, 15) array: x, y, w, h, 5 landmarks (x,y), score."""
        h, w = image.shape[:2]
        self.detector.setInputSize((w, h))
        _, faces = self.detector.detect(image)
        return np.empty((0, 15), np.float32) if faces is None else faces

    @staticmethod
    def largest(faces):
        return faces[np.argmax(faces[:, 2] * faces[:, 3])] if len(faces) else None

    def align(self, image, face) -> np.ndarray:
        """112x112 aligned face crop (what the recognizer actually sees)."""
        return self.recognizer.alignCrop(image, face)

    def embed_aligned(self, aligned) -> np.ndarray:
        feat = self.recognizer.feature(aligned).flatten().astype(np.float32)
        return feat / (np.linalg.norm(feat) + 1e-10)

    def embed(self, image, face) -> np.ndarray:
        return self.embed_aligned(self.align(image, face))


def draw_face(frame, face, label=None, color=(0, 200, 0)):
    x, y, w, h = map(int, face[:4])
    cv2.rectangle(frame, (x, y), (x + w, y + h), color, 2)
    if label:
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
        cv2.rectangle(frame, (x, y - th - 10), (x + tw + 8, y), color, -1)
        cv2.putText(frame, label, (x + 4, y - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
