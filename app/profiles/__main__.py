"""CLI: ``python -m app.profiles validate <file>…`` — validate profile YAML files (stage 09)."""

from __future__ import annotations

import sys
from pathlib import Path

from app.profiles.loader import ProfileError, load_profile_file


def validate(paths: list[str]) -> int:
    failures = 0
    for name in paths:
        path = Path(name)
        try:
            profile = load_profile_file(path)
        except ProfileError as exc:
            print(f"INVALID  {exc}")
            failures += 1
            continue
        flag = " (has facts to verify)" if profile.has_unverified_facts else ""
        print(f"OK       {path.name}: {profile.brand} {profile.model_family}, {len(profile.ecus)} ECUs{flag}")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) < 2 or args[0] != "validate":
        print("usage: python -m app.profiles validate <file.yaml> [<file.yaml> …]")
        return 2
    return validate(args[1:])


if __name__ == "__main__":
    raise SystemExit(main())
