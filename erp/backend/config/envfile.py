"""Citeste fisierul .env de pe server. Variabilele reale din sistem au prioritate."""
import os
from pathlib import Path


def load_env(path):
    path = Path(path)
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            name, value = line.split("=", 1)
            os.environ.setdefault(name.strip(), value.strip())


def set_values(path, values):
    """Schimba doar valorile date. Restul fisierului ramane neatins."""
    path = Path(path)
    lines = [
        line for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.split("=", 1)[0].strip() not in values
    ]
    lines += [f"{name}={value}" for name, value in values.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
