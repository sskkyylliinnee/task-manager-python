"""Сборка самостоятельного Planner.exe из корня репозитория на Windows x64."""

import hashlib
import json
import os
import ssl
import subprocess
import sys
import time
from pathlib import Path

import requests
from PIL import Image, ImageDraw

from app import __version__
from planner_desktop import PG_SHA256, PG_URL, PROJECT


def make_icon(path):
    # Геометрия знака из app/static/mark.svg.
    image = Image.new("RGBA", (640, 640))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, 639, 639), radius=192, fill="#6554ec")
    for x, y, color in [(33, 11, "#b6aeff"), (27, 12, "white")]:
        points = [(7 * 16, 20 * 16), (16 * 16, 29 * 16), (x * 16, y * 16)]
        draw.line(points, fill=color, width=64, joint="curve")
        for a, b in points:
            draw.ellipse((a - 32, b - 32, a + 32, b + 32), fill=color)
    image.save(path, sizes=[(i, i) for i in [16, 24, 32, 48, 64, 128, 256]])


def build():
    if sys.platform != "win32":
        raise SystemExit("Для сборки нужна Windows x64.")
    folder = PROJECT / "build"
    folder.mkdir(exist_ok=True)
    tag = None
    if os.getenv("GITHUB_RUN_NUMBER") and os.getenv("GITHUB_RUN_ATTEMPT"):
        tag = f"build-{os.environ['GITHUB_RUN_NUMBER']}-{os.environ['GITHUB_RUN_ATTEMPT']}"
    metadata = folder / "build.json"
    version = os.getenv("PLANNER_RELEASE_VERSION", __version__)
    if version != __version__:
        raise SystemExit("Номер выпуска в CHANGELOG.md и app/__init__.py должен совпадать.")
    metadata.write_text(
        json.dumps({"tag": tag, "version": version, "built_at": time.time()}), encoding="utf-8"
    )
    icon = folder / "planner.ico"
    make_icon(icon)
    archive = folder / "postgres.tgz"
    if not archive.exists():
        with requests.get(PG_URL, stream=True, timeout=90) as response:
            response.raise_for_status()
            with archive.open("wb") as file:
                for block in response.iter_content(1024 * 1024):
                    file.write(block)
    with archive.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != PG_SHA256:
            raise SystemExit(
                "Неверная контрольная сумма build/postgres.tgz. Удалите файл и повторите сборку."
            )
    args = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onefile",
        "--windowed",
        "--noupx",
        "--name",
        "Planner",
        "--icon",
        str(icon),
        "--specpath",
        str(folder),
        "--workpath",
        str(folder / "pyinstaller"),
        "--distpath",
        str(PROJECT / "dist"),
        "--hidden-import",
        "webview.platforms.winforms",
        "--hidden-import",
        "webview.platforms.edgechromium",
        "--hidden-import",
        "sqlalchemy.dialects.postgresql.psycopg",
        "--hidden-import",
        "psycopg_binary",
        "--collect-all",
        "clr_loader",
        "--collect-all",
        "pythonnet",
        "--collect-data",
        "tzdata",
        "--exclude-module",
        "tkinter",
        "--exclude-module",
        "PIL",
    ]
    # Некоторые поставки Python загружают дополнительный список отозванных
    # сертификатов рядом с ssl.py при создании каждого SSLContext.
    extra_ca = Path(ssl.__file__).with_name("codex-rejected-cas.pem")
    if extra_ca.is_file():
        args.extend(["--add-data", f"{extra_ca}:."])
    for file, target in [
        (archive, "."),
        (metadata, "."),
        (icon, "."),
        ("app/static", "app/static"),
        ("alembic.ini", "."),
        ("migrations/*.py", "migrations"),
        ("migrations/versions/*.py", "migrations/versions"),
    ]:
        args.extend(["--add-data", f"{PROJECT / file}:{target}"])
    subprocess.run([*args, str(PROJECT / "windows_app.py")], cwd=PROJECT, check=True)


if __name__ == "__main__":
    build()
