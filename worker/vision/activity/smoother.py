"""Turns flickering per-frame labels into a steady state.

Each frame's label goes into a rolling window. The state switches only when a new label has been
the window's clear majority for the dwell time. The switch is then dated back to where the new
label's run began, so the smoothing delay does not move time from one state to another.
"""

from __future__ import annotations

from collections import Counter, deque


class StateSmoother:
    def __init__(self, window_seconds: float = 3.0, dwell_seconds: float = 3.0, dwell_overrides: dict | None = None):
        self.window = window_seconds
        self.dwell = dwell_seconds
        self.dwell_overrides = dwell_overrides or {}
        self.history: deque[tuple[float, str]] = deque()
        self.state: str | None = None
        self._candidate: str | None = None
        self._majority_since = 0.0  # when the candidate became the majority (dwell counts from here)
        self._run_start = 0.0  # where the candidate's run began (the switch is dated from here)

    def _run_start_of(self, label: str) -> float:
        """Start of the suffix of the window where `label` most outnumbers everything else."""
        best, score, start = 0, 0, self.history[-1][0]
        for t, lbl in reversed(self.history):
            score += 1 if lbl == label else -1
            if score > best:
                best, start = score, t
        return start

    def update(self, t: float, label: str | None, first_seen: float | None = None) -> float | None:
        """Add this frame's label. Returns the (back-dated) switch time if the state changed."""
        if label is not None:
            self.history.append((t, label))
        while self.history and self.history[0][0] < t - self.window:
            self.history.popleft()
        if not self.history:
            return None
        majority, votes = Counter(lbl for _, lbl in self.history).most_common(1)[0]
        if votes * 2 <= len(self.history) or majority == self.state:  # unclear, or no change
            self._candidate = None
            return None
        if majority != self._candidate:
            self._candidate, self._majority_since = majority, t
            self._run_start = self._run_start_of(majority)
        if t - self._majority_since < self.dwell_overrides.get(majority, self.dwell):
            return None
        if self.state is None and first_seen is not None:
            switched_at = first_seen  # the first state covers the track from its first sighting
        else:
            switched_at = self._run_start
        self.state, self._candidate = majority, None
        return switched_at
