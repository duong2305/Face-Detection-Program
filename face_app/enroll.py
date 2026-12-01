"""Two ways to 'train' (enroll) a person: from photos, or live from the camera.

The core pieces (`process_photo`, `LiveEnrollment`) have no UI, so both the
command-line menu and the desktop app use them.
"""
import time
from dataclasses import dataclass, field

import cv2
import numpy as np

from . import config
from .database import FaceDatabase
from .engine import FaceEngine, draw_face
from .utils import expand_image_paths, imread, open_camera, read_frame, shrink, window_closed


# ---------------------------------------------------------------- photos ----

@dataclass
class PhotoResult:
    path: object
    ok: bool
    message: str
    embedding: np.ndarray | None = None
    crop: np.ndarray | None = None


def process_photo(engine: FaceEngine, path) -> PhotoResult:
    img = imread(path)
    if img is None:
        return PhotoResult(path, False, "Can't read this file")
    img = shrink(img)
    faces = engine.detect(img)
    if len(faces) == 0:
        return PhotoResult(path, False, "No face found")
    aligned = engine.align(img, engine.largest(faces))
    msg = "OK" if len(faces) == 1 else f"OK ({len(faces)} faces, used the largest)"
    return PhotoResult(path, True, msg, engine.embed_aligned(aligned), aligned)


def enroll_from_photos(engine: FaceEngine, db: FaceDatabase, name: str, paths) -> int:
    files = expand_image_paths(paths)
    if not files:
        print("No image files found.")
        return 0
    results = [process_photo(engine, f) for f in files]
    for r in results:
        print(f"  [{'ok' if r.ok else 'skip'}] {r.path.name}: {r.message}")
    good = [r for r in results if r.ok]
    name = confirm_identity_cli(db, name, [r.embedding for r in good])
    if name is None:
        print("Cancelled. Nothing was saved.")
        return 0
    name = db.add(name, [r.embedding for r in good], [r.crop for r in good])
    print(f"Added {len(good)}/{len(files)} photo(s) for '{name}'.")
    return len(good)


def confirm_identity_cli(db: FaceDatabase, name: str, embeddings) -> str | None:
    """If the new samples look like someone already enrolled under another
    name, ask what to do. Returns the name to save under, or None to cancel."""
    found = db.find_existing(embeddings, exclude=name)
    if not found:
        return name
    other, score = found
    print(f"\n  This face looks like '{other}' ({score:.0%} match), "
          f"who is already enrolled with {len(db.people[other])} samples.")
    answer = input(f"  [A]dd to '{other}' (recommended) / [S]ave as '{name}' / [C]ancel: ").strip().lower()
    if answer in ("", "a"):
        return other
    return name if answer == "s" else None


# ---------------------------------------------------------------- camera ----

@dataclass
class LiveEnrollment:
    """Feed camera frames in; it collects good face samples at a steady pace."""
    engine: FaceEngine
    target: int = 0
    embeddings: list = field(default_factory=list)
    crops: list = field(default_factory=list)
    _last: float = 0.0

    def __post_init__(self):
        self.target = self.target or config.LIVE_SAMPLES

    @property
    def count(self):
        return len(self.embeddings)

    @property
    def done(self):
        return self.count >= self.target

    def process(self, frame):
        """Draws on `frame`; returns (status message, is_good)."""
        faces = self.engine.detect(frame)
        if len(faces) == 1:
            if time.time() - self._last >= config.CAPTURE_INTERVAL and not self.done:
                aligned = self.engine.align(frame, faces[0])
                self.embeddings.append(self.engine.embed_aligned(aligned))
                self.crops.append(aligned)
                self._last = time.time()
            draw_face(frame, faces[0], color=(94, 197, 34))
            return "Great - slowly turn your head left, right, up and down", True
        for f in faces:
            draw_face(frame, f, color=(68, 68, 239))
        if len(faces) > 1:
            return "Only one person in view, please", False
        return "No face detected - look at the camera", False


def enroll_from_camera(engine: FaceEngine, db: FaceDatabase, name: str,
                       samples: int | None = None) -> int:
    win = f"Training: {name}  (q / Esc to stop)"
    session = LiveEnrollment(engine, samples or 0)
    cap = open_camera()
    try:
        while not session.done:
            ok, frame = read_frame(cap)
            if not ok:
                print("Camera stopped sending frames.")
                break
            msg, good = session.process(frame)
            _draw_progress(frame, session.count, session.target, msg,
                           (0, 200, 0) if good else (0, 0, 255))
            cv2.imshow(win, frame)
            if cv2.waitKey(1) & 0xFF in (ord("q"), 27) or window_closed(win):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()

    if session.count < 3:
        print(f"Only {session.count} sample(s) captured - not saved (need at least 3).")
        return 0
    name = confirm_identity_cli(db, name, session.embeddings)
    if name is None:
        print("Cancelled. Nothing was saved.")
        return 0
    name = db.add(name, session.embeddings, session.crops)
    print(f"Captured {session.count} sample(s) for '{name}'.")
    return session.count


def _draw_progress(img, done, total, msg, color):
    h, w = img.shape[:2]
    cv2.rectangle(img, (0, h - 60), (w, h), (30, 30, 30), -1)
    bar_w = int((w - 20) * done / total)
    cv2.rectangle(img, (10, h - 22), (10 + bar_w, h - 10), (0, 200, 0), -1)
    cv2.rectangle(img, (10, h - 22), (w - 10, h - 10), (200, 200, 200), 1)
    cv2.putText(img, f"{msg}   [{done}/{total}]", (10, h - 32),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
