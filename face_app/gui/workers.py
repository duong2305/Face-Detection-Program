"""Background threads so the camera and photo processing never freeze the UI."""
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage

from ..enroll import LiveEnrollment, process_photo
from ..recognize import annotate
from ..utils import open_camera, read_frame
from .widgets import to_qimage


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
