"""Raw activity label for one person in one frame (docs/ARCHITECTURE.md section 5).

Checked in order, first match wins:
  1. phone    a phone in the hand or at the face (walking or not)
  2. idle     walking (passing a desk is not working at it)
  3. working  hands within reach of a work object, not clearly turned away from it
  4. idle     anything else while in view
None means "can't tell this frame" (too few body points): it casts no vote in the smoother.
"""

from __future__ import annotations

from .features import ActivityParams, PersonFeatures

PHONE, WORKING, IDLE, AWAY = "phone", "working", "idle", "away"
STATES = (WORKING, PHONE, IDLE, AWAY)
ACTIVE_STATES = {WORKING}


def raw_label(f: PersonFeatures, p: ActivityParams | None = None) -> str | None:
    """`f.work_class` is only set when a work object is within reach (see compute_features)."""
    if not f.usable:
        return None
    if f.phone_in_hand or f.phone_near_face:
        return PHONE
    if f.walking:
        return IDLE
    if f.work_class is not None and not f.facing_away:
        return WORKING
    return IDLE
