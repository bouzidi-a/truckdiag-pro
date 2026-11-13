# Third-party notices

TruckDiag Pro uses the following third-party components. Each is the property of its authors and is used under its
own licence. This list covers the runtime dependencies shipped with the application; development-only tools
(pytest, pytest-qt, pypdf) are not distributed.

| Component | Purpose | Licence |
|---|---|---|
| **PySide6 / Qt** | GUI toolkit | **LGPL v3** (Qt). Linked dynamically; the Qt libraries are replaceable by the user, as the LGPL requires. |
| **SQLAlchemy** | Database ORM | MIT |
| **Alembic** | Database migrations | MIT |
| **Pydantic** / pydantic-core | Data validation | MIT |
| **python-can** | CAN interface layer | LGPL v3 |
| **cantools** | DBC parsing (optional, runtime) | MIT |
| **PyQtGraph** | Live-data graphs | MIT |
| **ReportLab** | PDF report generation | BSD |
| **Bitstream Vera fonts** | Embedded report font (bundled with ReportLab) | Bitstream Vera Fonts Copyright (permissive) |
| **pyserial** | Serial adapters | BSD |
| **PyYAML** | YAML parsing of data files | MIT |
| **platformdirs** | Per-user data folder | MIT |

## LGPL compliance (Qt via PySide6, python-can)

- The application links to these libraries **dynamically**; it does not statically embed or modify them.
- The corresponding library files are shipped unmodified in the install folder, so a user may replace them with a
  compatible version.
- The full LGPL v3 text is included with the PySide6 and python-can distributions and is reproduced in the
  installer's licence pages.

## Data

The application ships a small, hand-written SPN/FMI set with sources; it does **not** include copyrighted SAE
J1939 tables. A licensed J1939 Digital Annex or DBC may be loaded by the user at runtime and is not redistributed.

*Licences above are stated to the best of the authors' knowledge; verify each component's licence text in its own
distribution before public release (owner decision D14).*
