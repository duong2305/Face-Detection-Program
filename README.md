# Face-Detection-Program
This is a Face Detection Program. You can train the model with live camera or with existing photos.

## Setup
```
pip install -r requirements.txt
python main.py
```
The two model files (~38 MB) download into `models/` on first run.

## Menu
1. **Train from photos**: pick one or more photos (or a folder) of a person.
2. **Train live with the camera**: captures 20 samples while you slowly move your head.
3. **Recognize with the camera**: live boxes with name and similarity score.
4. **Recognize in a photo**
5. **List / delete people**

Training more than once for the same name adds samples. Mixing photo and live
samples, and different lighting or glasses, improves accuracy.

## How it works
- **YuNet** finds faces. **SFace** turns each face into a 128-number fingerprint.
- "Training" saves those fingerprints in `data/faces/<name>/`. No slow model training is needed.
- A face matches a person when the cosine similarity is at least `MATCH_THRESHOLD`
  (see `face_app/config.py`). Raise it to make matching stricter.

## For later: Windows integration
`python main.py verify --user "YourName"` exits with code **0** if it sees you
within 10 s, and **1** otherwise. From Python: `face_app.verify(engine, db, user="YourName")`.
An app launcher can use this as its gate.

> ⚠️ There is no liveness / anti-spoofing yet, so a photo of you held up to the
> camera can pass. Add that before using it to protect anything sensitive.
