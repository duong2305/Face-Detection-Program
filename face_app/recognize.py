"""Recognition: live camera view, single photo, and verify() for integrations."""
import time

import cv2

from . import config
from .database import FaceDatabase
from .engine import FaceEngine, draw_face
from .utils import imread, open_camera, shrink, window_closed


def identify(engine: FaceEngine, db: FaceDatabase, image):
    """Yield (face, name or None, score) for every face in the image."""
    for face in engine.detect(image):
        name, score = db.match(engine.embed(image, face))
        yield face, name, score


def annotate(engine, db, image):
    results = list(identify(engine, db, image))
    for face, name, score in results:
        if name:
            draw_face(image, face, f"{name} {score:.2f}", (0, 170, 0))
        else:
            draw_face(image, face, f"Unknown {score:.2f}", (0, 0, 220))
    return results


def recognize_camera(engine: FaceEngine, db: FaceDatabase):
    win = "Face recognition  (q / Esc to quit)"
    cap = open_camera()
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                print("Camera stopped sending frames.")
                break
            annotate(engine, db, frame)
            cv2.imshow(win, frame)
            if cv2.waitKey(1) & 0xFF in (ord("q"), 27) or window_closed(win):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()


def recognize_photo(engine: FaceEngine, db: FaceDatabase, path):
    img = imread(path)
    if img is None:
        print(f"Can't read {path}")
        return
    img = shrink(img)
    results = annotate(engine, db, img)
    if not results:
        print("No faces found.")
    for _, name, score in results:
        print(f"  {name or 'Unknown'}  (similarity {score:.2f})")
    win = "Result  (any key to close)"
    cv2.imshow(win, img)
    while cv2.waitKey(100) == -1 and not window_closed(win):
        pass
    cv2.destroyAllWindows()


def verify(engine: FaceEngine, db: FaceDatabase, user: str | None = None,
           timeout: float = config.VERIFY_TIMEOUT,
           required_frames: int = config.VERIFY_FRAMES,
           show: bool = True) -> str | None:
    """Watch the camera until a known face is seen for `required_frames`
    consecutive frames. Returns the person's name, or None on timeout/cancel.
    If `user` is given, only that person is accepted.

    This is the hook for future Windows integration (e.g. "open app X only
    if verify(user='me') succeeds").
    """
    if not db.people:
        return None
    win = "Verifying...  (Esc to cancel)"
    cap = open_camera()
    streak_name, streak = None, 0
    deadline = time.time() + timeout
    try:
        while time.time() < deadline:
            ok, frame = cap.read()
            if not ok:
                break
            results = list(identify(engine, db, frame))
            hits = [n for _, n, _ in results if n and (user is None or n == user)]
            name = hits[0] if hits else None
            if name and name == streak_name:
                streak += 1
            else:
                streak_name, streak = name, (1 if name else 0)
            if streak >= required_frames:
                return streak_name
            if show:
                for face, n, s in results:
                    ok_face = n and (user is None or n == user)
                    draw_face(frame, face, f"{n or 'Unknown'} {s:.2f}",
                              (0, 170, 0) if ok_face else (0, 0, 220))
                cv2.imshow(win, frame)
                if cv2.waitKey(1) & 0xFF == 27 or window_closed(win):
                    break
        return None
    finally:
        cap.release()
        if show:
            cv2.destroyAllWindows()
