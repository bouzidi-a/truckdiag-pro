"""Suggest a vehicle profile from the vehicle's make/model/VIN (stage 09). The user always confirms."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.profiles.loader import LoadedProfile, ProfileLibrary


@dataclass(frozen=True)
class Suggestion:
    key: str
    score: int
    reason: str  # "vin" / "make_model" / "make"


def _vin_matches(profile, vin: str) -> bool:
    return any(re.search(pattern, vin, re.IGNORECASE) for pattern in profile.selection.vin_patterns)


def suggest(library: ProfileLibrary, *, make: str = "", model: str = "", vin: str | None = None) -> list[Suggestion]:
    """Profiles that could fit, best first. A VIN pattern match is strongest, then make+model, then make."""
    make_l, model_l = make.strip().casefold(), model.strip().casefold()
    out: list[Suggestion] = []
    for loaded in library.all():
        profile = loaded.profile
        selection = profile.selection
        makes = {m.casefold() for m in selection.makes} or {profile.brand.casefold()}
        keywords = [k.casefold() for k in selection.model_keywords]
        if vin and selection.vin_patterns and _vin_matches(profile, vin):
            out.append(Suggestion(profile.key, 3, "vin"))
        elif make_l and make_l in makes and model_l and any(k in model_l for k in keywords):
            out.append(Suggestion(profile.key, 2, "make_model"))
        elif make_l and make_l in makes:
            out.append(Suggestion(profile.key, 1, "make"))
    return sorted(out, key=lambda s: -s.score)


def best(library: ProfileLibrary, *, make: str = "", model: str = "", vin: str | None = None) -> LoadedProfile | None:
    suggestions = suggest(library, make=make, model=model, vin=vin)
    return library.get(suggestions[0].key) if suggestions else None
