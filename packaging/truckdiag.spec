# PyInstaller spec for TruckDiag Pro (stage 13). One-folder build.
#   pyinstaller packaging/truckdiag.spec
# Produces dist/TruckDiagPro/ with the exe, Qt plugins, and all data files (seeds, profiles, circuit templates,
# air/brake limits, migrations, language files, report fonts). project_root() resolves to the bundle dir at
# runtime (sys._MEIPASS), so data files keep their repository-relative paths.

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parent  # packaging/ -> repo root

datas = [
    (str(ROOT / "databases"), "databases"),
    (str(ROOT / "profiles"), "profiles"),
    (str(ROOT / "migrations"), "migrations"),
    (str(ROOT / "app" / "i18n"), "app/i18n"),
    (str(ROOT / "app" / "gui" / "design" / "assets"), "app/gui/design/assets"),
    (str(ROOT / "app" / "assistants" / "circuit" / "templates"), "app/assistants/circuit/templates"),
    (str(ROOT / "app" / "assistants" / "air_brake" / "limits.yaml"), "app/assistants/air_brake"),
    (str(ROOT / "app" / "reports" / "fonts"), "app/reports/fonts"),
]
# ReportLab ships the Vera fonts used for French accents; alembic ships its script templates.
datas += collect_data_files("reportlab")
datas += collect_data_files("alembic")

# python-can interface backends and cantools are imported lazily; pull them in explicitly.
hiddenimports = collect_submodules("can") + collect_submodules("cantools")

a = Analysis(
    [str(ROOT / "app" / "__main__.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="TruckDiagPro",
    console=False,  # GUI app: no console window
    icon=None,      # add an .ico before public release
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    name="TruckDiagPro",
)
