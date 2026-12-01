"""Two ways to 'train' (enroll) a person: from photos, or live from the camera."""
import time

import cv2

from . import config
from .database import FaceDatabase
from .engine import FaceEngine, draw_face
from .utils import expand_image_paths, imread, open_camera, shrink, window_closed


def enroll_from_photos(engine: FaceEngine, db: FaceDatabase, name: str, paths) -> int:
    files = expand_image_paths(paths)
    if not files:
        print("No image files found.")
        return 0

    embeddings, crops = [], []
    for f in files:
        img = imread(f)
        if img is None:
            print(f"  [skip] can't read {f.name}")
            continue
        img = shrink(img)
        faces = engine.detect(img)
        if len(faces) == 0:
            print(f"  [skip] no face in {f.name}")
            continue
        if len(faces) > 1:
            print(f"  [note] {len(faces)} faces in {f.name}, using the largest")
        face = engine.largest(faces)
        aligned = engine.align(img, face)
        embeddings.append(engine.embed_aligned(aligned))
        crops.append(aligned)
        print(f"  [ok]   {f.name}")

    db.add(name, embeddings, crops)
    print(f"Added {len(embeddings)}/{len(files)} photo(s) for '{name}'.")
    return len(embeddings)


def enroll_from_camera(engine: FaceEngine, db: FaceDatabase, name: str,
                       samples: int = config.LIVE_SAMPLES) -> int:
    win = f"Training: {name}  (q / Esc to stop)"
    cap = open_camera()
    embeddings, crops = [], []
    last = 0.0
    try:
        while len(embeddings) < samples:
            ok, frame = cap.read()
            if not ok:
                print("Camera stopped sending frames.")
                break
            faces = engine.detect(frame)
            view = frame.copy()

            if len(faces) == 1:
                draw_face(view, faces[0])
                if time.time() - last >= config.CAPTURE_INTERVAL:
                    aligned = engine.align(frame, faces[0])
                    embeddings.append(engine.embed_aligned(aligned))
                    crops.append(aligned)
                    last = time.time()
                msg, color = "Slowly turn your head a little left/right/up/down", (0, 200, 0)
            elif len(faces) > 1:
                for f in faces:
                    draw_face(view, f, color=(0, 0, 255))
                msg, color = "Only one person in view, please", (0, 0, 255)
            else:
                msg, color = "No face detected - look at the camera", (0, 0, 255)

            _draw_progress(view, len(embeddings), samples, msg, color)
            cv2.imshow(win, view)
            if cv2.waitKey(1) & 0xFF in (ord("q"), 27) or window_closed(win):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()

    if len(embeddings) < 3:
        print(f"Only {len(embeddings)} sample(s) captured - not saved (need at least 3).")
        return 0
    db.add(name, embeddings, crops)
    print(f"Captured {len(embeddings)} sample(s) for '{name}'.")
    return len(embeddings)


def _draw_progress(img, done, total, msg, color):
    h, w = img.shape[:2]
    cv2.rectangle(img, (0, h - 60), (w, h), (30, 30, 30), -1)
    bar_w = int((w - 20) * done / total)
    cv2.rectangle(img, (10, h - 22), (10 + bar_w, h - 10), (0, 200, 0), -1)
    cv2.rectangle(img, (10, h - 22), (w - 10, h - 10), (200, 200, 200), 1)
    cv2.putText(img, f"{msg}   [{done}/{total}]", (10, h - 32),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
