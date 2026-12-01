"""Small helpers: Unicode-safe image I/O and camera opening (Windows friendly)."""
import sys
from pathlib import Path

import cv2
import numpy as np

from . import config

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}


def imread(path) -> np.ndarray | None:
    """cv2.imread fails on non-ASCII Windows paths; decode from bytes instead."""
    try:
        data = np.fromfile(str(path), dtype=np.uint8)
    except OSError:
        return None
    return cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None


def imwrite(path, image) -> bool:
    ok, buf = cv2.imencode(Path(path).suffix or ".jpg", image)
    if ok:
        buf.tofile(str(path))
    return ok


def shrink(image, max_side=config.MAX_IMAGE_SIDE):
    h, w = image.shape[:2]
    scale = max_side / max(h, w)
    if scale >= 1:
        return image
    return cv2.resize(image, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)


def expand_image_paths(paths) -> list[Path]:
    """Turn a mix of files and folders into a flat list of image files."""
    out = []
    for p in map(Path, paths):
        if p.is_dir():
            out += sorted(f for f in p.rglob("*") if f.suffix.lower() in IMAGE_EXTS)
        elif p.suffix.lower() in IMAGE_EXTS:
            out.append(p)
    return out


def open_camera(index: int | None = None) -> cv2.VideoCapture:
    index = config.CAMERA_INDEX if index is None else index
    # DirectShow opens much faster than the default MSMF backend on Windows.
    backends = [cv2.CAP_DSHOW, cv2.CAP_ANY] if sys.platform == "win32" else [cv2.CAP_ANY]
    for backend in backends:
        cap = cv2.VideoCapture(index, backend)
        if cap.isOpened():
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
            return cap
        cap.release()
    raise RuntimeError(f"Could not open camera #{index}. Is it in use or blocked by privacy settings?")


def read_frame(cap: cv2.VideoCapture):
    """Read one frame, mirrored if the MIRROR_CAMERA setting is on."""
    ok, frame = cap.read()
    if ok and config.MIRROR_CAMERA:
        frame = cv2.flip(frame, 1)
    return ok, frame


def window_closed(name: str) -> bool:
    try:
        return cv2.getWindowProperty(name, cv2.WND_PROP_VISIBLE) < 1
    except cv2.error:
        return True
