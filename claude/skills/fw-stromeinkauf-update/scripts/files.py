import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import config


def recalculate(path):
    scripts = sorted(Path.home().glob(config.RECALC_GLOB))
    if not scripts:
        raise SystemExit("recalc.py des xlsx-Skills nicht gefunden")
    run = subprocess.run([sys.executable, scripts[-1], path, "90"], capture_output=True, text=True)
    report = json.loads(run.stdout)
    if report.get("status") != "success":
        raise SystemExit(f"{path.name}: Neuberechnung fehlgeschlagen: {report}")


def is_open(path):
    return (path.parent / f".~lock.{path.name}#").exists()


def save_all(files, originals):
    blocked = [path.name for path, _ in files if is_open(path)]
    if blocked:
        raise SystemExit(f"Nichts gespeichert, noch geöffnet: {', '.join(blocked)}")
    changed = [path.name for path, content in originals.items() if path.read_bytes() != content]
    if changed:
        raise SystemExit(f"Nichts gespeichert, währenddessen geändert: {', '.join(changed)}")
    backup = config.BACKUP_DIR / f"{datetime.now():%Y%m%d-%H%M%S}"
    backup.mkdir(parents=True)
    for path, _ in files:
        shutil.copy2(path, backup / path.name)
    for path, new in files:
        shutil.copyfile(new, path)
    print(f"Gespeichert: {', '.join(path.name for path, _ in files)}\nSicherung: {backup}")
