# Face-Detection-Program
This is a Face Detection Program. You can train the model with live camera or with existing photos.

## Setup
```
pip install -r requirements.txt
python app.py
```
The two model files (~38 MB) download into `models/` on first run.

## Desktop app (`python app.py`)
- **Home**: stats and quick actions.
- **Recognize**: live camera with names and match scores, or check a single photo.
- **Train**: type or pick a person, then either
  - **Live camera**: captures 20 samples while you slowly move your head, or
  - **From photos**: drag and drop photos or a folder, then press *Train*.
- **People**: everyone enrolled, with an avatar. Add samples, open their folder, or delete them.
- **Settings**: match threshold, detection confidence, camera, verification options.
  Saved to `data/settings.json`.

Training more than once for the same name adds samples. Mixing photo and live
samples, and different lighting or glasses, improves accuracy.

## Command line (`python main.py`)
The original text menu is still available, with the same features.

## How it works
- **YuNet** finds faces. **SFace** turns each face into a 128-number fingerprint.
- "Training" saves those fingerprints in `data/faces/<name>/`. No slow model training is needed.
- A face matches a person when the cosine similarity is at least the match threshold
  (Settings page, or `face_app/config.py`). Raise it to make matching stricter.

## Project layout
```
app.py                 desktop app entry point
main.py                command-line menu + `verify` command
face_app/
  engine.py            face detection + embeddings (OpenCV YuNet / SFace)
  database.py          stores people in data/faces/
  enroll.py            training from photos / camera
  recognize.py         recognition + verify()
  config.py            settings (defaults + data/settings.json)
  gui/                 PySide6 desktop app (theme, widgets, workers, pages/)
```

## For later: Windows integration
`python main.py verify --user "YourName"` exits with code **0** if it sees you
within 10 s, and **1** otherwise. From Python: `face_app.verify(engine, db, user="YourName")`.
An app launcher can use this as its gate.

> ⚠️ There is no liveness / anti-spoofing yet, so a photo of you held up to the
> camera can pass. Add that before using it to protect anything sensitive.
