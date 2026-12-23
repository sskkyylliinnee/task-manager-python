"""Планер для Windows. Окно WebView2 управляет временем жизни API и базы данных."""

import ctypes
import os
import socket
import sys
import threading
import time
import traceback
from pathlib import Path

import webview

from desktop_controls import DesktopControls
from planner_desktop import PROJECT, LocalSettings, database_home, install_postgres, local_database

FROZEN = getattr(sys, "frozen", False)
APP_DIR = Path(sys.executable).parent if FROZEN else PROJECT
VERIFY = "--verify" in sys.argv
SPLASH = (
    """<!doctype html><html lang="ru"><meta charset="utf-8">
<style>
body { margin:0; display:grid; height:100vh; place-content:center; text-align:center;
background:#f5f6fa; color:#232638; font:15px "Segoe UI",sans-serif }
@media(prefers-color-scheme:dark) {body{background:#151824;color:#ebeef9}}
svg {margin:auto} h1{font-size:28px; margin:16px 0 6px}
p {margin:0; opacity:.72} progress {margin:24px auto; accent-color:#6554ec}
</style>"""
    + (PROJECT / "app/static/mark.svg")
    .read_text(encoding="utf-8")
    .replace("<svg ", '<svg width="64" height="64" ')
    + "<h1>Планер</h1><p>Открываем задачи…</p><progress></progress></html>"
)


def data_folder(options: LocalSettings) -> Path:
    if "home" in options.model_fields_set:
        return (APP_DIR / options.home).resolve()
    local = APP_DIR / ".planner"
    if (local / "planner-desktop-db" / "PG_VERSION").exists() or (
        local / "postgres-location.txt"
    ).exists():
        return local
    return Path(os.environ["LOCALAPPDATA"]) / "Planner"


def prepare_database(home: Path, url: str) -> None:
    os.environ["DATABASE_URL"] = url
    from alembic import command
    from alembic.config import Config

    from app.seed import main as add_examples

    command.upgrade(Config(str(PROJECT / "alembic.ini")), "head")
    marker = home / "planner-desktop-db" / "demo.done"
    if not marker.exists():
        add_examples()
        marker.touch()


def serve(window, closing, controls):
    import uvicorn

    from app.db import get_engine
    from app.main import app

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}/"
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                log_config=None,
                access_log=False,
                loop="asyncio",
                http="h11",
                ws="none",
                proxy_headers=False,
                timeout_graceful_shutdown=10,
            )
        )
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]})
        thread.start()
        try:
            while not server.started:
                if closing.wait(0.05):
                    return
                if not thread.is_alive():
                    raise RuntimeError("Не удалось запустить локальный сервер.")
            if closing.is_set():
                return
            if controls:
                controls.attach(window, url)
            window.load_url(url)
            if VERIFY:
                deadline = time.monotonic() + 40
                while time.monotonic() < deadline:
                    if closing.wait(0.2):
                        raise RuntimeError("Окно закрылось до завершения проверки.")
                    if window.evaluate_js(
                        "document.querySelector('#tasks .column') !== null && "
                        "document.getElementById('notice').hidden"
                    ):
                        print("READY", flush=True)
                        window.destroy()
                        return
                raise RuntimeError("Не удалось отобразить доску задач.")
            while not closing.wait(0.25):
                if not thread.is_alive():
                    raise RuntimeError("Локальный сервер неожиданно завершил работу.")
        finally:
            server.should_exit = True
            thread.join()
            get_engine().dispose()


def show_error(message):
    if not VERIFY:
        ctypes.windll.user32.MessageBoxW(None, message, "Планер", 0x10)


def desktop(home: Path, options: LocalSettings, closing, controls):
    finished = threading.Event()
    failures = []
    webview.settings["ALLOW_FILE_URLS"] = False
    width = min(1360, int(ctypes.windll.user32.GetSystemMetrics(0) * 0.90))
    height = min(920, int(ctypes.windll.user32.GetSystemMetrics(1) * 0.87))
    window = webview.create_window(
        "Планер",
        html=SPLASH,
        width=width,
        height=height,
        min_size=(760, 550),
        hidden=VERIFY,
        text_select=True,
        zoomable=True,
        background_color="#f5f6fa",
    )
    window.events.closed += closing.set

    def start():
        try:
            if not window.events.loaded.wait(30):
                raise RuntimeError("Проверьте установку Microsoft Edge WebView2 Runtime.")
            if closing.is_set():
                return
            db_home = database_home(home)
            if options.pg_bin:
                bin_dir = (APP_DIR / options.pg_bin).resolve()
            else:
                archive = PROJECT / "postgres.tgz" if FROZEN else None
                bin_dir = install_postgres(db_home, archive)
            if not (bin_dir / "pg_ctl.exe").is_file():
                raise RuntimeError("Не найден PostgreSQL 17. Проверьте PLANNER_PG_BIN.")
            if closing.is_set():
                return
            with local_database(db_home, bin_dir) as url:
                prepare_database(db_home, url)
                if not closing.is_set():
                    serve(window, closing, controls)
        except (Exception, SystemExit) as exc:
            traceback.print_exc()
            failures.append(exc)
            if not closing.is_set():
                window.destroy()
        finally:
            finished.set()

    webview.start(
        start,
        gui="edgechromium",
        private_mode=False,
        storage_path=str(home / "WebView2"),
        icon=str(PROJECT / "planner.ico") if FROZEN else None,
    )
    closing.set()
    finished.wait()
    if failures:
        error = failures[0]
        message = (
            str(error)
            if isinstance(error, (SystemExit, RuntimeError))
            else "Не удалось открыть Планер."
        )
        show_error(f"{message}\n\nЖурнал работы приложения\n{home / 'planner-app.log'}")
        return 1
    print("CLOSED", flush=True)
    return 0


def main():
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Planner.Tasks.Desktop")
    options = LocalSettings(_env_file=APP_DIR / ".env.local")
    home = data_folder(options)
    home.mkdir(parents=True, exist_ok=True)
    os.chdir(PROJECT)
    if FROZEN:
        # Не подменяем DLL PostgreSQL библиотеками из временной папки PyInstaller.
        ctypes.windll.kernel32.SetDllDirectoryW(None)
        sys.stdout = sys.stderr = (home / "planner-app.log").open(
            "a", encoding="utf-8", buffering=1
        )
    # ОС освобождает блокировку и при аварийном завершении процесса.
    import msvcrt

    with (home / "planner-desktop.lock").open("a+b") as lock:
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            show_error("Планер уже открыт или завершает работу. Проверьте панель задач.")
            return 1
        closing = threading.Event()
        controls = (
            DesktopControls(closing, PROJECT / "build.json") if FROZEN and not VERIFY else None
        )
        result = desktop(home, options, closing, controls)
    if controls and not result:
        try:
            controls.restart_if_ready()
        except (OSError, ValueError):
            traceback.print_exc()
            show_error(
                "Не удалось установить обновление. Старая версия сохранена. Откройте Планер снова."
            )
            return 1
    return result


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        traceback.print_exc()
        show_error(
            f"Не удалось запустить Планер. Проверьте WebView2 и доступ к папке данных.\n{exc}"
        )
        sys.exit(1)
