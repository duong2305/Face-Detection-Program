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

    def resolve_name(self, name: str) -> str:
        """Return the enrolled spelling if `name` matches someone ignoring case.
        Windows folders are case-insensitive, so 'duong' and 'Duong' must be
        the same person or one would overwrite the other's data."""
        name = validate_name(name)
        for existing in self.people:
            if existing.casefold() == name.casefold():
                return existing
        return name

    def add(self, name, embeddings, crops=()) -> str:
        """Append samples to a person (created if new). Returns the name used."""
        name = self.resolve_name(name)
        if not len(embeddings):
            return name
        folder = self.root / name
        (folder / "samples").mkdir(parents=True, exist_ok=True)
        new = np.vstack(embeddings).astype(np.float32)
        start = 0
        if name in self.people:
            start = len(self.people[name])
            new = np.vstack([self.people[name], new])
        np.save(folder / "embeddings.npy", new)
        self.people[name] = new
        stamp = time.strftime("%Y%m%d-%H%M%S")
        for i, crop in enumerate(crops, start):
            imwrite(folder / "samples" / f"{stamp}_{i:03d}.jpg", crop)
        return name

    def delete(self, name) -> bool:
        folder = self.root / name
        if name not in self.people or not folder.is_dir():
            return False
        shutil.rmtree(folder)
        del self.people[name]
        return True

    def folder(self, name):
        return self.root / name

    def avatar_path(self, name):
        """Most recent sample crop for a person, or None."""
        samples = sorted((self.root / name / "samples").glob("*.jpg"))
        return samples[-1] if samples else None

    def total_samples(self) -> int:
        return sum(len(e) for e in self.people.values())

    def match(self, embedding, threshold: float | None = None):
        """Return (name or None, best similarity score)."""
        threshold = config.MATCH_THRESHOLD if threshold is None else threshold
        best_name, best = None, -1.0
        # Snapshot: the camera thread may match while the UI adds/deletes people.
        for name, embs in list(self.people.items()):
            score = float(np.max(embs @ embedding))
            if score > best:
                best_name, best = name, score
        return (best_name if best >= threshold else None), best

    def find_existing(self, embeddings, exclude: str | None = None):
        """Do these new samples belong to someone already enrolled?

        Returns (name, typical score) when most samples match the same enrolled
        person other than `exclude` (the name being trained), else None.
        A majority is required so one odd frame can't trigger it.
        """
        if not len(embeddings) or not self.people:
            return None
        exclude = exclude.casefold() if exclude else None
        votes: dict[str, list[float]] = {}
        for emb in embeddings:
            name, score = self.match(emb)
            if name and name.casefold() != exclude:
                votes.setdefault(name, []).append(score)
        if not votes:
            return None
        name, scores = max(votes.items(), key=lambda kv: len(kv[1]))
        if len(scores) * 2 <= len(embeddings):
            return None
        return name, float(np.median(scores))
