# Report fonts

TruckDiag Pro embeds a TrueType font (subset) in every PDF so French accents render correctly regardless of the
viewer's installed fonts.

- **Default: Bitstream Vera.** The Vera TrueType files ship with ReportLab (a project dependency) and are found on
  its font search path by file name, so no copy is kept in this folder. Bitstream Vera is freely redistributable
  under the Bitstream Vera Fonts Copyright (permissive); the licence text is included in the ReportLab
  distribution (`reportlab/fonts/`).
- **Fuller coverage (optional).** To support scripts Vera does not cover (for example Arabic, owner decision D12),
  drop a four-style family into this folder and it is used instead of Vera:
  `DejaVuSans.ttf`, `DejaVuSans-Bold.ttf`, `DejaVuSans-Oblique.ttf`, `DejaVuSans-BoldOblique.ttf`.
  Include the font's licence file here when you add it (DejaVu and Noto are both freely redistributable).

See `app/reports/fonts.py` for the registration logic.
