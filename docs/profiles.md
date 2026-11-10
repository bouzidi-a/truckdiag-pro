# Vehicle profiles — how to write and extend them (stage 09)

A **vehicle profile** tailors TruckDiag Pro to a truck family without any code change: which ECUs to expect,
where the connector is, which live parameters matter, and the typical diagnostic workflows. Profiles are plain
YAML files — data only, no code runs from them.

- Shipped profiles: `profiles/*.yaml` next to the app (`renault_premium_lander.yaml`, `man_tga.yaml`,
  `man_tgs.yaml`, `volvo_fh.yaml`). **Do not edit these in place.**
- Your own profiles: `%LOCALAPPDATA%\TruckDiagPro\profiles\*.yaml`. A file here with the same `key` as a shipped
  one **overrides** it. The way to change a shipped profile is: copy it there, change the copy, reload.

## The golden rule: no invented facts

Every OEM fact carries a **source** and a **verification** state:

| `verification` | Meaning | Badge |
|---|---|---|
| `verified` | A cited, checkable public source (e.g. SAE J1939). | green |
| `workshop_experience` | Your own experience — put yourself (or your shop) in `source`. | blue |
| `requires_oem_verification` | Not confirmed yet — shown as "verify with OEM wiring diagram". | orange |

The shipped profiles ship almost everything OEM-specific as `requires_oem_verification`, because the author has
no verified source for this truck's actual connector, pin-out, CAN topology or ECU addresses. **That is on
purpose.** Your job (owner check #1) is to confirm what you know and change the badge, with a real `source`.

## Editing a profile

1. In the app, open **Vehicle profile**, pick a profile, press **Open YAML file**.
2. Copy it into your profiles folder (above) if it is a shipped one.
3. Change a fact. Each fact looks like:

   ```yaml
   location:
     value: "Behind a flap on the lower dashboard, driver's side"
     source: "My workshop, measured on 3 Premium Lander trucks"
     verification: workshop_experience
   ```

   Change `value`, write a real `source`, and set `verification` to `verified` or `workshop_experience`.
4. Back in the app, press **Reload profiles**. Errors (if any) name the file and the problem.

Validate from the command line without the app:

```bash
python -m app.profiles validate profiles/renault_premium_lander.yaml
```

## What a profile contains

- `key`, `brand`, `model_family`, `supported_years`.
- `selection`: how a vehicle is matched — `makes`, `model_keywords`, `vin_patterns` (regex on the VIN).
- `ecus`: name (EN/FR), `expected_sa` (the J1939 source address; the *preferred* address is standard, but confirm
  the truck uses it), `function`, `optional`.
- `connector`: connector type (a stage-03 connector id), location, primary/secondary CAN channels, bitrate,
  adapter-cable ids, ignition requirement, OEM differences — each a sourced fact.
- `can_topology`: buses, bitrates, gateway notes.
- `live_parameters`: signal keys from `databases/seed/signals.yaml` (e.g. `engine_speed`, `coolant_temp`).
- `workflows`: named check sequences (EN/FR), each with a source and optional safety notes shown first.
- `documentation_references`: your own references.

The full schema is `app/profiles/schema.py`. When the app loads a vehicle with a profile, it compares the ECUs it
hears on the bus with the profile's expected ones (missing = highlighted), offers the profile's live parameters
and workflows, and (once you fill in a verified connector) pre-selects the connector and cable in the wizard.
