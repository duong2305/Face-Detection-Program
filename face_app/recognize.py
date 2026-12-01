"""Recognition: live camera view, single photo, and verify() for integrations."""
import time

import cv2

from . import config
from .database import FaceDatabase
from .engine import FaceEngine, draw_face
from .utils import imread, open_camera, read_frame, shrink, window_closed

GREEN, RED = (94, 197, 34), (68, 68, 239)  # BGR


def identify(engine: FaceEngine, db: FaceDatabase, image):
    """Yield (face, name or None, score) for every face in the image."""
    for face in engine.detect(image):
        name, score = db.match(engine.embed(image, face))
        yield face, name, score


def annotate(engine, db, image, allowed=None):
    """Draw boxes on `image`; returns [(face, name or None, score)].
    `allowed(name) -> bool` decides who is drawn green (default: anyone known)."""
    results = list(identify(engine, db, image))
    for face, name, score in results:
        good = name is not None and (allowed is None or allowed(name))
        draw_face(image, face, f"{name or 'Unknown'}  {score:.0%}", GREEN if good else RED)
    return results


class Verification:
    """Feed camera frames in; succeeds once an allowed person is recognized in
    `required` consecutive frames. Shared by the CLI, the app and the watcher."""

    def __init__(self, engine, db, allowed_users=None, required: int | None = None):
        self.engine, self.db = engine, db
        self.allowed_users = {u.casefold() for u in (allowed_users or ())}
        self.required = required or config.VERIFY_FRAMES
        self.streak_name: str | None = None
        self.streak = 0
        self.last_results = []

    def is_allowed(self, name) -> bool:
        return bool(name) and (not self.allowed_users or name.casefold() in self.allowed_users)

    def process(self, frame, draw=True) -> str | None:
        """Returns the verified name once the streak is long enough, else None."""
        if draw:
            results = annotate(self.engine, self.db, frame, self.is_allowed)
        else:
            results = list(identify(self.engine, self.db, frame))
        self.last_results = results
        hits = [n for _, n, _ in results if self.is_allowed(n)]
        name = hits[0] if hits else None
        if name and name == self.streak_name:
            self.streak += 1
        else:
            self.streak_name, self.streak = name, (1 if name else 0)
        return self.streak_name if self.streak >= self.required else None


def recognize_camera(engine: FaceEngine, db: FaceDatabase):
    win = "Face recognition  (q / Esc to quit)"
    cap = open_camera()
    try:
        while True:
            ok, frame = read_frame(cap)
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
           timeout: float | None = None, required_frames: int | None = None,
           show: bool = True) -> str | None:
    """Command-line face check (OpenCV window). Watch the camera until a known
    face is seen for `required_frames` consecutive frames. Returns the
    person's name, or None on timeout/cancel. If `user` is given, only that
    person is accepted. (The tray watcher uses `Verification` with a Qt popup.)
    """
    if not db.people:
        return None
    timeout = config.VERIFY_TIMEOUT if timeout is None else timeout
    check = Verification(engine, db, [user] if user else None, required_frames)
    win = "Verifying...  (Esc to cancel)"
    camera_deadline = time.time() + config.CAMERA_START_TIMEOUT
    cap = open_camera()
    deadline = None                       # counts from the first picture, not from opening
    try:
        while deadline is None or time.time() < deadline:
            ok, frame = read_frame(cap)
            if not ok:
                if deadline is None and time.time() < camera_deadline:
                    time.sleep(0.05)      # camera still warming up
                    continue
                break
            if deadline is None:
                deadline = time.time() + timeout
            if who := check.process(frame, draw=show):
                return who
            if show:
                cv2.imshow(win, frame)
                if cv2.waitKey(1) & 0xFF == 27 or window_closed(win):
                    break
        return None
    finally:
        cap.release()
        if show:
            cv2.destroyAllWindows()
