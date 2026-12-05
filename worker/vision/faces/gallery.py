"""The face gallery: every known person, their face fingerprints and a thumbnail.

Saved to a folder for now (gallery.json, embeddings.npz, thumbs/<id>.jpg); the backend's
database takes this over in step 5. Faces are biometric data: the folder must never be committed.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .reader import cosine


@dataclass
class Person:
    id: str
    label: str
    embeddings: list[np.ndarray] = field(default_factory=list)
    qualities: list[float] = field(default_factory=list)
    thumbnail: np.ndarray | None = None
    created_at: float = field(default_factory=time.time)


@dataclass
class Match:
    person_id: str | None  # None = no confident match
    best: float
    second: float


class Gallery:
    def __init__(self, max_per_person: int = 10) -> None:
        self.persons: dict[str, Person] = {}
        self.max_per_person = max_per_person
        self.next_number = 1

    def __len__(self) -> int:
        return len(self.persons)

    def add_person(self, embeddings, qualities, thumbnail) -> Person:
        p = Person(str(uuid.uuid4()), f"Person {self.next_number}", thumbnail=thumbnail)
        self.next_number += 1
        self.persons[p.id] = p
        self.learn(p.id, embeddings, qualities)
        return p

    def learn(self, person_id: str, embeddings, qualities) -> None:
        """Add fingerprints; keep the best `max_per_person` by quality."""
        p = self.persons[person_id]
        p.embeddings += list(embeddings)
        p.qualities += list(qualities)
        order = np.argsort(p.qualities)[::-1][: self.max_per_person]
        p.embeddings = [p.embeddings[i] for i in order]
        p.qualities = [p.qualities[i] for i in order]

    def similarity(self, embeddings: np.ndarray, person_id: str) -> float:
        """For each of the track's faces take its best match in the person's gallery; average those."""
        g = np.stack(self.persons[person_id].embeddings)
        return float(cosine(embeddings, g).max(axis=1).mean())

    def match(self, embeddings: np.ndarray, candidates, min_cosine: float, min_margin: float) -> Match:
        scores = sorted(((self.similarity(embeddings, pid), pid) for pid in candidates), reverse=True)
        if not scores:
            return Match(None, 0.0, 0.0)
        best, pid = scores[0]
        second = scores[1][0] if len(scores) > 1 else 0.0
        ok = best >= min_cosine and best - second >= min_margin
        return Match(pid if ok else None, best, second)

    def save(self, folder: str | Path) -> None:
        folder = Path(folder)
        (folder / "thumbs").mkdir(parents=True, exist_ok=True)
        meta = {
            "next_number": self.next_number,
            "persons": [
                {"id": p.id, "label": p.label, "qualities": p.qualities, "created_at": p.created_at}
                for p in self.persons.values()
            ],
        }
        (folder / "gallery.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
        np.savez(folder / "embeddings.npz", **{p.id: np.stack(p.embeddings) for p in self.persons.values()})
        for p in self.persons.values():
            if p.thumbnail is not None:
                cv2.imwrite(str(folder / "thumbs" / f"{p.id}.jpg"), p.thumbnail)

    @classmethod
    def load(cls, folder: str | Path, max_per_person: int = 10) -> Gallery:
        folder = Path(folder)
        g = cls(max_per_person)
        if not (folder / "gallery.json").exists():
            return g
        meta = json.loads((folder / "gallery.json").read_text(encoding="utf-8"))
        embs = np.load(folder / "embeddings.npz")
        g.next_number = meta["next_number"]
        for m in meta["persons"]:
            thumb_path = folder / "thumbs" / f"{m['id']}.jpg"
            g.persons[m["id"]] = Person(
                m["id"], m["label"], list(embs[m["id"]]), m["qualities"],
                cv2.imread(str(thumb_path)) if thumb_path.exists() else None, m["created_at"],
            )  # fmt: skip
        return g
