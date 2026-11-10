# Stage 09 — Vehicle profiles: YAML system, Renault Premium Lander, MAN TGA/TGS and Volvo FH skeletons

Branch: `stage/09-vehicle-profiles` · Depends on: stage 08 · Read first: `CLAUDE.md`, spec §7, §17
(no invented OEM data).

## Open decisions
- **Resolved 2026-11-10 — D6:** YAML (safe loader) validated by Pydantic v2.
- **Resolved 2026-11-10 — OEM facts:** the owner supplies and verifies them from workshop experience and
  documentation. Shipped profiles contain **no invented OEM data**: only genuinely standard facts (SAE J1939
  preferred addresses, generic live parameters) are marked `verified` with their SAE source; every OEM-specific
  fact (connector type/location, CAN topology, the truck's actual ECU addresses) ships as
  `requires_oem_verification` for the owner to confirm (owner check #1).

## Goal
Editable vehicle profiles, without code changes, that tailor the app to a truck family: which ECUs to expect,
where the connector is, which live parameters matter, brand-specific fault guidance and workflows. Renault
Premium Lander is the complete working example; MAN TGA, MAN TGS and Volvo FH get the same structure with the
facts that can be sourced. (Merges original phases 6 and 10.)

## Scope in
- **Profile schema** (Pydantic, versioned `schema_version`): brand, model family, supported years, engine
  families (e.g. DXi 11 / DXi 13 for Premium Lander), gearbox families, selection rules (VIN pattern / user
  choice / configuration answer), ECU list (name, expected J1939 SA if known, function, optional), diagnostic
  connector location (text + optional image path), CAN topology (buses, bitrates, gateway notes), known
  communication modules, common live parameters (SPN references to stage 06 signals), common fault-code
  references (links into stage 04 guidance with brand-specific rows), safety notes, typical workflows
  (named sequences of checks, e.g. low-power, no-start, air-pressure), documentation references.
  **Every fact field has a sibling `source` and `verification` (`verified` / `requires_oem_verification` /
  `workshop_experience`).**
- **Connector section** in every profile (from the owner's connector request, `docs/01-connector-module-request.md`
  §6): expected diagnostic connector type (reference to a stage-03 `DiagnosticConnector` id), connector location,
  primary J1939 CAN channel (pins + bitrate), possible secondary CAN channels, typical bitrate, adapter-cable
  requirements (reference to stage-03 `AdapterCable` ids), ignition requirements for diagnosis, safety notes,
  known OEM-specific differences. All of it `source` + `verification`; connector location, CAN topology and
  OEM-specific pins default to **"verify with OEM wiring diagram"**. The stage-03 wizard pre-selects connector,
  cable, channel and bitrate from the vehicle's profile (user confirms), and `DiagnosticConnector.vehicle_profiles`
  is filled from the profiles.
- **Loader/validator**: loads `profiles/*.yaml` + user profiles from the data dir; clear validation errors with
  file/line; a CLI `python -m app.profiles validate <file>`.
- **Profile editor** (simple form + "open YAML in editor" + reload) in the Vehicle profile tab; user copies
  override shipped ones, never edit shipped files in place.
- **Integration**: vehicle record (stage 08) selects a profile (auto-suggest from make/model/VIN, user
  confirms); ECU discovery compares found vs expected ECUs (missing ECU → communication fault class in stage 04);
  dashboard/live table offer the profile's parameter list; fault detail shows brand-specific guidance rows
  with their source; workflow stepper can load the profile's typical workflows as test-plan templates.
- **Profiles shipped**:
  - `renault_premium_lander.yaml` — complete structure: DXi 11 / DXi 13 selection, engine ECU, gearbox ECU,
    EBS/ABS, vehicle electronic control unit, air-production management, suspension ECU, instrument cluster,
    retarder ECU, aftertreatment ECU where applicable; connector location; CAN details; workflows for low
    power, no start, air pressure. Facts without a verified source marked `requires_oem_verification`.
  - `man_tga.yaml`, `man_tgs.yaml`, `volvo_fh.yaml` — same structure, minimal sourced content, everything else
    explicitly empty or `requires_oem_verification`.
- Profile documentation `docs/profiles.md`: how to write/extend a profile (for the owner).

## Scope out
- Proprietary OEM protocols or OEM fault-code tables (not in v1). Images/diagrams beyond a placeholder
  (owner may add later).

## Files / modules to create
`app/profiles/{schema,loader,matcher,__main__}.py`, `profiles/*.yaml`, `app/gui/tabs/vehicle_profile_tab.py`,
`docs/profiles.md`, migration, tests.

## Data / DB changes
Migration: `vehicle_profiles` (id, key, brand, model_family, version, file_path, file_hash, is_user, loaded_at),
`vehicles.profile_id` FK; brand-specific rows in `fault_guidance` get `profile_key`.

## Safety constraints
- No OEM fact without `source` or `requires_oem_verification`; the UI shows the verification badge next to
  every OEM fact.
- Profile files are data only (YAML safe load, no code execution, no plugins executing from profiles).
- Profile safety notes (e.g. air suspension, tilt cab) shown before related workflows.

## Tests required
- Schema validation of all shipped profiles; a test fails if any fact lacks source/verification.
- Every profile's connector section references existing connector/cable ids; OEM pins, channels and locations
  without a source carry "verify with OEM wiring diagram"; wizard pre-selection from a profile works.
- Invalid YAML / wrong types produce readable errors with location.
- Matcher: suggestion from make/model/VIN; user override.
- Expected-vs-found ECU comparison with a simulator scenario matching the Renault profile.
- User profile overrides shipped profile with the same key.

## Definition of done
Selecting Renault Premium Lander on a vehicle changes the ECU expectations, parameter list, fault guidance and
offered workflows; MAN/Volvo profiles load and validate. Tests green; CHANGELOG; status updated.

## Owner checks before approving
1. Review every fact in the Renault profile; mark what you can verify from experience or documents (and say which
   source). This is the most important review in the project.
2. Add what you know for MAN TGA/TGS and Volvo FH, with sources.
3. Edit a profile copy yourself following `docs/profiles.md` — was it understandable?
