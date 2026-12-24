"""Проверка официальных сборок Планера и настройка запуска при входе в Windows."""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import requests

REPOSITORY = "sskkyylliinnee/task-manager-python"
LATEST = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "Planner.Tasks.Desktop"
MAX_SIZE = 250 * 1024 * 1024


def autostart(exe: Path, enabled: bool | None = None) -> bool:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            current, _ = winreg.QueryValueEx(key, RUN_NAME)
    except FileNotFoundError:
        current = None
    command = f'"{exe}"'
    if enabled is None:
        return current == command
    if not enabled and current != command:
        return False
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, command)
        else:
            winreg.DeleteValue(key, RUN_NAME)
    return enabled


def build_number(tag: str) -> tuple[int, int]:
    match = re.fullmatch(r"build-([0-9]+)-([0-9]+)", tag)
    if not match:
        raise ValueError("Неизвестный формат версии")
    return int(match[1]), int(match[2])


@dataclass(frozen=True)
class Release:
    tag: str
    url: str
    size: int
    sha256: str
    version: str | None = None


def newer_release(data: dict, installed: dict) -> Release | None:
    if data.get("draft") or data.get("prerelease"):
        return None
    tag = data["tag_name"]
    number = build_number(tag)
    if installed["tag"]:
        if number <= build_number(installed["tag"]):
            return None
    elif datetime.fromisoformat(data["published_at"]).timestamp() <= installed["built_at"]:
        return None
    expected = f"https://github.com/{REPOSITORY}/releases/download/{tag}/Planner.exe"
    for asset in data["assets"]:
        if asset["name"] != "Planner.exe":
            continue
        digest = asset.get("digest") or ""
        if (
            asset["browser_download_url"] != expected
            or not 0 < asset["size"] <= MAX_SIZE
            or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest)
        ):
            raise ValueError("Некорректные данные обновления")
        match = re.match(r"Планер (\d+\.\d+(?:\.\d+)?) — ", data.get("name") or "")
        return Release(tag, expected, asset["size"], digest[7:], match[1] if match else None)
    raise ValueError("В выпуске нет Planner.exe")


def download(
    release: Release,
    target: Path,
    closing: threading.Event,
    progress: Callable[[int], None] | None = None,
) -> None:
    last = -1

    def report(percent: int):
        nonlocal last
        if closing.is_set():
            raise InterruptedError
        if progress and percent != last:
            progress(percent)
            last = percent

    report(0)
    size = 0
    with requests.get(release.url, stream=True, timeout=(8, 30)) as response:
        response.raise_for_status()
        if not response.url.startswith("https://"):
            raise ValueError("Небезопасный адрес загрузки")
        with target.open("xb") as file:
            for chunk in response.iter_content(128 * 1024):
                if closing.is_set():
                    raise InterruptedError
                size += len(chunk)
                if size > release.size:
                    raise ValueError("Размер файла не совпадает")
                file.write(chunk)
                report(90 * size // release.size)
    if size != release.size:
        raise ValueError("Размер файла не совпадает")
    # Последние 10% — проверка записанного файла. До сверки хеша не показываем 100%.
    digest = hashlib.sha256()
    with target.open("rb") as file:
        while chunk := file.read(512 * 1024):
            digest.update(chunk)
            report(90 + min(9, 10 * file.tell() // release.size))
    if digest.hexdigest() != release.sha256:
        raise ValueError("Контрольная сумма файла не совпадает")
    report(100)


def replace_executable(exe: Path, staged: Path, sha256: str):
    # После закрытия окна переименовываем старый образ на том же диске.
    with staged.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != sha256:
            raise ValueError("Загруженный файл изменён")
    backup = exe.with_name("." + exe.name + ".previous")
    os.replace(exe, backup)
    try:
        os.replace(staged, exe)
        subprocess.Popen(
            [str(exe)], cwd=exe.parent, env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
        )
    except OSError:
        os.replace(backup, exe)
        raise


class DesktopControls:
    """Методы доступны только в собственном окне, без системных команд в HTTP API."""

    def __init__(self, closing, metadata: Path):
        self.closing = closing
        self.exe = Path(sys.executable)
        self.installed = json.loads(metadata.read_text(encoding="utf-8"))
        self.available = None
        self.pending = None
        self.lock = threading.Lock()

    def attach(self, window, url):
        def trusted():
            if self.closing.is_set() or window.get_current_url() != url:
                raise PermissionError("Недоступно вне окна Планера")

        def desktop_settings():
            trusted()
            try:
                enabled = autostart(self.exe)
            except OSError:
                enabled = None
            version = self.installed.get("version") or self.installed["tag"] or "Локальная сборка"
            return {"autostart": enabled, "version": version}

        def set_autostart(enabled):
            trusted()
            if type(enabled) is not bool:
                raise ValueError("Ожидается переключатель")
            return autostart(self.exe, enabled)

        def save_tasks():
            import webview

            from app.export import atomic_write

            trusted()
            paths = window.create_file_dialog(
                webview.FileDialog.SAVE,
                save_filename=f"planner-{datetime.now():%Y-%m-%d}.json",
                file_types=("JSON (*.json)",),
            )
            if not paths:
                return None
            trusted()
            target = Path(paths[0])
            if target.suffix.lower() != ".json":
                raise ValueError("Выберите файл JSON")
            with requests.Session() as client:
                client.trust_env = False
                response = client.get(url + "api/transfer", timeout=60, allow_redirects=False)
                response.raise_for_status()
                rows = response.json()
            with atomic_write(target) as output:
                json.dump(rows, output, ensure_ascii=False, indent=2)
            return len(rows)

        def check_updates():
            trusted()
            with self.lock:
                self.available = None
                with requests.get(LATEST, timeout=(5, 10), allow_redirects=False) as response:
                    response.raise_for_status()
                    self.available = newer_release(response.json(), self.installed)
                if self.available:
                    return {"tag": self.available.tag, "version": self.available.version}
                return None

        def install_update(tag):
            trusted()

            def progress(percent):
                window.run_js(f"updateProgress({percent})")

            with self.lock:
                release = self.available
                if self.pending or not release or release.tag != tag:
                    raise ValueError("Проверьте обновления ещё раз")
                folder = tempfile.TemporaryDirectory(prefix=".planner-update-", dir=self.exe.parent)
                try:
                    download(release, Path(folder.name) / "Planner.exe", self.closing, progress)
                    self.closing.wait(0.35)
                    trusted()
                except Exception:
                    folder.cleanup()
                    raise
                self.pending = (folder, release)
                window.destroy()

        window.expose(desktop_settings, set_autostart, check_updates, install_update, save_tasks)

    def restart_if_ready(self):
        if self.pending:
            folder, release = self.pending
            with folder:
                replace_executable(self.exe, Path(folder.name) / "Planner.exe", release.sha256)
