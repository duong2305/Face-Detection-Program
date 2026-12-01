"""Stores known people on disk:

data/faces/<name>/embeddings.npy   (N x 128 face fingerprints)
data/faces/<name>/samples/*.jpg    (aligned crops, kept so you can re-embed
                                     everything later if you switch models)
"""
import re
import shutil
import time

import numpy as np

from . import config
from .utils import imwrite

_NAME_RE = re.compile(r"[\w\- ]{1,40}")


def validate_name(name: str) -> str:
    name = name.strip()
    if not _NAME_RE.fullmatch(name):
        raise ValueError("Name must be 1-40 letters, digits, spaces, '-' or '_'.")
    return name


class FaceDatabase:
    def __init__(self, root=config.DATA_DIR):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.people: dict[str, np.ndarray] = {}
        self.reload()

    def reload(self):
        self.people = {}
        for d in sorted(self.root.iterdir()):
            f = d / "embeddings.npy"
            if f.exists():
                self.people[d.name] = np.load(f)

    def summary(self) -> dict[str, int]:
        return {name: len(e) for name, e in self.people.items()}

    def add(self, name, embeddings, crops=()):
        name = validate_name(name)
        if not len(embeddings):
            return
        folder = self.root / name
        (folder / "samples").mkdir(parents=True, exist_ok=True)
        new = np.vstack(embeddings).astype(np.float32)
        if name in self.people:
            new = np.vstack([self.people[name], new])
        np.save(folder / "embeddings.npy", new)
        self.people[name] = new
        stamp = time.strftime("%Y%m%d-%H%M%S")
        for i, crop in enumerate(crops):
            imwrite(folder / "samples" / f"{stamp}_{i:03d}.jpg", crop)

    def delete(self, name) -> bool:
        folder = self.root / name
        if name not in self.people or not folder.is_dir():
            return False
        shutil.rmtree(folder)
        del self.people[name]
        return True

    def match(self, embedding, threshold=config.MATCH_THRESHOLD):
        """Return (name or None, best similarity score)."""
        best_name, best = None, -1.0
        for name, embs in self.people.items():
            score = float(np.max(embs @ embedding))
            if score > best:
                best_name, best = name, score
        return (best_name if best >= threshold else None), best
