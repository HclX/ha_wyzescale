"""Home Assistant side profiles: attribute every weigh-in to a person by weight, independent of the scale's
own user table (which is unreliable). Pure Python so it can be unit tested without Home Assistant."""
from __future__ import annotations

from dataclasses import dataclass, field

GUEST_ID = "guest"


@dataclass
class Profile:
    id: str
    name: str
    reference_kg: float                 # last known weight; follows the person as new weigh-ins are attributed
    tolerance_kg: float = 3.0
    scale_user_ids: list[str] = field(default_factory=list)   # optional: scale user ids (hex) always mapped here

    @classmethod
    def from_dict(cls, d: dict) -> "Profile":
        return cls(id=d["id"], name=d["name"], reference_kg=float(d["reference_kg"]),
                   tolerance_kg=float(d.get("tolerance_kg", 3.0)), scale_user_ids=list(d.get("scale_user_ids", [])))

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "reference_kg": self.reference_kg,
                "tolerance_kg": self.tolerance_kg, "scale_user_ids": self.scale_user_ids}


def attribute(weight_kg: float, scale_user_id: str | None, profiles: list[Profile]) -> str:
    """Return the profile id for a weigh-in, or GUEST_ID.

    1. A scale user id explicitly mapped to a profile wins.
    2. Otherwise the profile whose reference weight is closest, if within its tolerance.
    3. Otherwise guest.
    """
    if scale_user_id:
        for p in profiles:
            if scale_user_id in p.scale_user_ids:
                return p.id
    best, best_d = None, None
    for p in profiles:
        d = abs(weight_kg - p.reference_kg)
        if d <= p.tolerance_kg and (best_d is None or d < best_d):
            best, best_d = p, d
    return best.id if best else GUEST_ID


def attribute_and_track(weight_kg: float, scale_user_id: str | None, profiles: list[Profile]) -> str:
    """Attribute a weigh-in and move the chosen profile's reference weight to it (tracks slow drift)."""
    pid = attribute(weight_kg, scale_user_id, profiles)
    for p in profiles:
        if p.id == pid:
            p.reference_kg = weight_kg
    return pid
