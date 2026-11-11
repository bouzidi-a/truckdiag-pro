"""Circuit Test Assistant (stage 10): step-by-step electrical tests of a sensor or actuator.

Templates are plain YAML (same validation approach as vehicle profiles) — data only, no code runs from them. The
engine records measurements, interprets each against an expected range and writes a cautious summary into the
session's test plan. No summary ever declares a part defective (CLAUDE.md wording rules); every numeric
expectation carries a ``source`` and a ``verification`` state, and an expectation without a verified source is
shown as "verify with OEM wiring diagram".
"""
