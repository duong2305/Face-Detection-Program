"""Background threads so the camera and photo processing never freeze the UI."""
import time

from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage

from .. import config
from ..enroll import LiveEnrollment, process_photo
from ..recognize import Verification, annotate
from ..utils import open_camera, read_frame
from .widgets import to_qimage

_detached_workers: list = []   # face checks cancelled while their camera was still opening


class CameraWorker(QThread):
    """mode='recognize': emits detections every frame.
    mode='enroll':    collects samples; emits progress, then enroll_done."""

    frame = Signal(QImage)
    detections = Signal(list)                 # [(name | None, score)]
    progress = Signal(int, int, str, bool)    # count, target, message, good
    enroll_done = Signal(object)              # LiveEnrollment
    failed = Signal(str)

    def __init__(self, engine, db, mode="recognize", target=0, parent=None):
        super().__init__(parent)
        self.engine, self.db, self.mode, self.target = engine, db, mode, target
        self.session: LiveEnrollment | None = None
        self.paused = False   # enroll mode: keep showing video but collect nothing
        self._running = True

    def stop(self):
        self._running = False
        self.wait(3000)

    def run(self):
        try:
            cap = open_camera()
        except RuntimeError as e:
            self.failed.emit(str(e))
            return
        if self.mode == "enroll":
            self.session = LiveEnrollment(self.engine, self.target)
        try:
            while self._running:
                ok, frame = read_frame(cap)
                if not ok:
                    self.failed.emit("The camera stopped sending frames.")
                    break
                if self.session is None:
                    results = annotate(self.engine, self.db, frame)
                    self.detections.emit([(n, s) for _, n, s in results])
                elif not self.paused:
                    msg, good = self.session.process(frame)
                    self.progress.emit(self.session.count, self.session.target, msg, good)
                self.frame.emit(to_qimage(frame))
                if self.session is not None and self.session.done:
                    self.enroll_done.emit(self.session)
                    break
        finally:
            cap.release()


class VerifyWorker(QThread):
    """Face check: succeeds after `required` consecutive matching frames."""

    frame = Signal(QImage)
    camera_ready = Signal()              # first picture arrived: the countdown starts now
    progress = Signal(int, int, str)     # streak, required, status text
    result = Signal(object, str)         # name | None, reason

    def __init__(self, engine, db, allowed_users=None, timeout=None, required=None, parent=None):
        super().__init__(parent)
        self.check = Verification(engine, db, allowed_users, required)
        self.timeout = config.VERIFY_TIMEOUT if timeout is None else timeout
        self._running = True

    def stop(self, wait=True):
        self._running = False
        if wait:
            self.wait(3000)
        if self.isRunning():
            # Still stuck opening the camera (can't be interrupted). Let it finish
            # on its own instead of freezing the window or being destroyed mid-run.
            self.setParent(None)
            _detached_workers.append(self)

    def _status(self) -> str:
        results = self.check.last_results
        if not results:
            return "No face detected. Look at the camera."
        names = [n for _, n, _ in results]
        if any(self.check.is_allowed(n) for n in names):
            return f"Recognized {self.check.streak_name}. Hold still…"
        known = next((n for n in names if n), None)
        if known:
            return f"{known} isn't allowed to open this."
        return "Face not recognized."

    def run(self):
        camera_deadline = time.time() + config.CAMERA_START_TIMEOUT
        try:
            cap = open_camera()
        except RuntimeError:
            self.result.emit(None, "camera unavailable")
            return
        outcome = (None, "timed out")
        deadline = None                  # set when the first picture arrives
        try:
            while True:
                if not self._running:
                    outcome = (None, "cancelled")
                    break
                ok, frame = read_frame(cap)
                if deadline is None:     # camera still warming up: don't count this time
                    if not ok:
                        if time.time() >= camera_deadline:
                            outcome = (None, "camera didn't start")
                            break
                        self.msleep(50)
                        continue
                    deadline = time.time() + self.timeout
                    self.camera_ready.emit()
                elif not ok:
                    outcome = (None, "camera stopped")
                    break
                if time.time() >= deadline:
                    break
                who = self.check.process(frame)
                self.progress.emit(self.check.streak, self.check.required, self._status())
                self.frame.emit(to_qimage(frame))
                if who:
                    outcome = (who, "verified")
                    break
        finally:
            cap.release()
        self.result.emit(*outcome)


class PhotoWorker(QThread):
    """Runs face detection + embedding on a list of photo files."""

    result = Signal(int, object)   # index, PhotoResult
    finished_all = Signal(list)    # [PhotoResult]

    def __init__(self, engine, paths, parent=None):
        super().__init__(parent)
        self.engine, self.paths = engine, list(paths)

    def run(self):
        results = []
        for i, path in enumerate(self.paths):
            r = process_photo(self.engine, path)
            results.append(r)
            self.result.emit(i, r)
        self.finished_all.emit(results)


class TaskWorker(QThread):
    """Run any function in the background."""

    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, *args, parent=None):
        super().__init__(parent)
        self.fn, self.args = fn, args

    def run(self):
        try:
            self.done.emit(self.fn(*self.args))
        except Exception as e:  # surfaced to the user in a dialog
            self.failed.emit(str(e))
