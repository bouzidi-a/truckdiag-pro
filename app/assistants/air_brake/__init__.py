"""Air-system and brake assistant (stage 11): guided pneumatic and brake checks behind a safety gate.

Every procedure is **readings only** — no valve is actuated and nothing is written to any brake/air ECU
(CLAUDE.md §11, spec §9). No procedure may run until the session's safety checklist is confirmed, and the
spec safety warning is always shown and can never be disabled. Default limits are typical workshop values marked
``requires_oem_verification``; the owner confirms them with a recorded source. Pressures are held canonically in
kPa and shown in the unit chosen in Settings (bar / kPa / psi); stroke is in millimetres.
"""
