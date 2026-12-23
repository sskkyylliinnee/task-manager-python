"""Локальный запуск Планера с отдельной базой PostgreSQL на Windows x64."""

import ctypes
import hashlib
import os
import platform
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import webbrowser
from contextlib import contextmanager
from pathlib import Path

import psycopg
import requests
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT = Path(__file__).resolve().parent
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PG_PACKAGE = "windows-x64-17.12.0-beta.19"
PG_URL = f"https://registry.npmjs.org/@embedded-postgres/windows-x64/-/{PG_PACKAGE}.tgz"
PG_SHA256 = "7abb702ed3b9b82fe2807e48938f53638ee61f91f9f79454895c28b9205b956a"


class LocalSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env.local", env_prefix="PLANNER_", extra="ignore")
    home: Path = PROJECT / ".planner"
    pg_bin: Path | None = None


def unpack_postgres(archive: Path, destination: Path):
    with archive.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != PG_SHA256:
            raise SystemExit("Контрольная сумма PostgreSQL не совпала. Установка отменена.")
    with tarfile.open(archive, "r:gz") as package:
        package.extractall(destination, filter="data")


def allow_postgres_user(directory: Path):
    # При повышенных правах владельцем временных файлов может быть группа
    # администраторов. PostgreSQL сбрасывает эти права перед запуском.
    # В новом закрытом каталоге даём доступ явно только текущей учётной записи.
    if os.name != "nt" or not ctypes.windll.shell32.IsUserAnAdmin():
        return
    system = Path(os.environ["SystemRoot"]) / "System32"
    identity = subprocess.check_output(
        [system / "whoami.exe", "/user", "/fo", "csv", "/nh"], creationflags=NO_WINDOW
    )
    sid = identity.strip().rsplit(b",", 1)[-1].strip(b'"').decode("ascii")
    subprocess.run(
        [system / "icacls.exe", directory, "/grant", f"*{sid}:(OI)(CI)F", "/q"],
        check=True,
        creationflags=NO_WINDOW,
    )


def finish_install(source: Path, target: Path):
    # Windows может ненадолго заблокировать только что распакованные файлы.
    # Повторяем только переименование, не скачивая и не распаковывая их заново.
    for delay in (0.1, 0.2, 0.4, 0.8, 1.6, 3.2):
        try:
            source.rename(target)
            return
        except OSError as exc:
            if getattr(exc, "winerror", None) not in (5, 32, 33) or target.exists():
                raise
            time.sleep(delay)
    source.rename(target)


def install_postgres(home: Path, archive: Path | None = None) -> Path:
    target = home / PG_PACKAGE
    if not target.is_dir():
        with tempfile.TemporaryDirectory(dir=home) as tmp:
            allow_postgres_user(Path(tmp))
            if archive is None:
                print("Загрузка PostgreSQL 17 для Windows x64…")
                archive = Path(tmp) / "postgres.tgz"
                with requests.get(PG_URL, stream=True, timeout=60) as response:
                    response.raise_for_status()
                    with archive.open("wb") as file:
                        for part in response.iter_content(1024 * 1024):
                            file.write(part)
            unpack_postgres(archive, Path(tmp))
            finish_install(Path(tmp) / "package" / "native", target)
    return target / "bin"


def native_path(path: Path) -> bool:
    """Утилиты PostgreSQL под Windows читают аргументы в системной кодировке."""
    if os.name != "nt":
        return True
    try:
        return str(path).encode("mbcs", "strict").decode("mbcs") == str(path)
    except UnicodeError:
        return False


def database_home(home: Path) -> Path:
    """Не переключаем существующую доску на пустую базу при смене локали."""
    home.mkdir(parents=True, exist_ok=True)
    pointer = home / "postgres-location.txt"
    data = home / "planner-desktop-db"
    if pointer.exists():
        target = Path(pointer.read_text(encoding="utf-8").strip())
        if (
            target.parent != Path(os.environ["ProgramData"])
            or not target.name.startswith("Planner-")
            or not target.is_absolute()
            or target.is_symlink()
            or target.is_junction()
            or not target.is_dir()
        ):
            raise SystemExit(f"Папка базы недоступна. Проверьте {pointer}")
        return target
    # Встроенный PostgreSQL загружает DLL и файлы локализации через пути
    # MAX_PATH. Оставляем место под каталог версии и вложенные файлы.
    long_path = os.name == "nt" and len(str(home).encode("mbcs", "replace")) + 84 >= 260
    if native_path(home) and (not long_path or (data / "PG_VERSION").is_file()):
        return home
    if data.is_dir() and any(data.iterdir()):
        raise SystemExit(f"Windows не может передать путь к существующей базе PostgreSQL: {data}")
    # При несовместимой кодовой странице даже --pwfile получает вместо букв '?'.
    # mkdtemp создаёт уникальный каталог с правами текущего пользователя.
    root = Path(os.environ["ProgramData"])
    if not root.is_absolute() or not str(root).isascii():
        raise SystemExit("Задайте PLANNER_HOME с путём из латинских букв.")
    target = Path(tempfile.mkdtemp(prefix="Planner-", dir=root))
    try:
        allow_postgres_user(target)
        with pointer.open("x", encoding="utf-8") as file:
            file.write(str(target))
    except OSError:
        target.rmdir()
        raise
    return target


@contextmanager
def init_templates(bin_dir: Path):
    # initdb включает абсолютное имя sql_features.txt в COPY. Сервер читает
    # SQL в UTF-8, а Windows передаёт этот путь в системной кодировке.
    share = bin_dir.parent / "share"
    if os.name != "nt" or str(share).isascii():
        yield []
        return
    for root in (tempfile.gettempdir(), os.getenv("ProgramData")):
        if not root or not root.isascii() or not Path(root).is_absolute():
            continue
        try:
            tmp = tempfile.TemporaryDirectory(prefix="planner-init-", dir=root)
        except OSError:
            continue
        with tmp:
            allow_postgres_user(Path(tmp.name))
            source = Path(tmp.name) / "share"
            shutil.copytree(share, source)
            yield ["-L", source]
            return
    raise SystemExit("Нет доступной временной папки с путём латиницей для запуска PostgreSQL.")


def initialize_database(bin_dir: Path, data: Path, password_file: Path):
    # initdb пытается проверить все родительские каталоги при создании папки.
    # После сброса прав администратора часть из них может быть недоступна.
    data.mkdir(exist_ok=True)
    with init_templates(bin_dir) as extra:
        result = subprocess.run(
            [
                bin_dir / "initdb.exe",
                "-D",
                data,
                "-U",
                "planner",
                "--auth=scram-sha-256",
                "--pwfile=" + str(password_file),
                "-E",
                "UTF8",
                "--locale=C",
                *extra,
            ],
            capture_output=True,
            creationflags=NO_WINDOW,
        )
    if result.returncode:
        log = data.parent / "planner-desktop.log"
        encoding = "mbcs" if os.name == "nt" else "utf-8"
        with log.open("a", encoding="utf-8") as file:
            file.write(f"\ninitdb (код {result.returncode})\n")
            file.write((result.stdout + result.stderr).decode(encoding, errors="replace"))
        raise SystemExit(f"Не удалось создать базу PostgreSQL. Подробности в файле {log}")


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def run(*args, env=None):
    subprocess.run(args, check=True, env=env, creationflags=NO_WINDOW)


def postgres_pid(data):
    try:
        with (data / "postmaster.pid").open("rb") as file:
            return int(file.readline())
    except FileNotFoundError:
        return None


def stop_database(ctl, data, started_pid):
    if started_pid is None or postgres_pid(data) != started_pid:
        return
    result = subprocess.run(
        [*ctl, "-m", "fast", "-w", "stop"],
        check=False,
        creationflags=NO_WINDOW,
        capture_output=True,
    )
    # Сервер мог завершиться между чтением PID и выполнением pg_ctl.
    if result.returncode and postgres_pid(data) == started_pid:
        sys.stderr.buffer.write(result.stdout + result.stderr)
        raise SystemExit(
            f"Не удалось остановить PostgreSQL. Журнал: {data.parent / 'planner-desktop.log'}"
        )


def stop_web(web, interrupted):
    if web is None or web.poll() is not None:
        return
    # Uvicorn получает Ctrl+C в том же окне и закрывает соединения.
    if interrupted:
        try:
            web.wait(timeout=12)
            return
        except subprocess.TimeoutExpired:
            pass
    web.terminate()
    web.wait(timeout=10)


def main():
    if sys.platform != "win32" or platform.machine().lower() not in ("amd64", "x86_64"):
        raise SystemExit("Для этого способа запуска нужна Windows x64.")
    os.chdir(PROJECT)
    options = LocalSettings()
    home = database_home(options.home.resolve())
    bin_dir = options.pg_bin or install_postgres(home)
    if not (bin_dir / "pg_ctl.exe").is_file():
        raise SystemExit(f"В {bin_dir} нет pg_ctl.exe. Проверьте PLANNER_PG_BIN.")
    interrupted = False

    def request_shutdown(signum, frame):
        # Не бросаем KeyboardInterrupt посреди работы с БД или закрытия HTTP.
        nonlocal interrupted
        interrupted = True

    previous = signal.signal(signal.SIGINT, request_shutdown)
    try:
        launch(home, bin_dir, lambda: interrupted)
    finally:
        signal.signal(signal.SIGINT, previous)
    if interrupted:
        print("Планер остановлен.", flush=True)


@contextmanager
def local_database(home: Path, bin_dir: Path):
    """Останавливаем только наш экземпляр PostgreSQL, включая выход по ошибке."""
    data = home / "planner-desktop-db"
    password_file = home / "planner-desktop.pass"
    log = home / "planner-desktop.log"
    ctl = [bin_dir / "pg_ctl.exe", "-D", data]
    if (
        postgres_pid(data)
        and subprocess.run(
            [*ctl, "status"], capture_output=True, creationflags=NO_WINDOW
        ).returncode
        == 0
    ):
        raise SystemExit("База уже запущена. Проверьте другое окно Планера.")
    if (data / "PG_VERSION").exists() and not password_file.is_file():
        raise SystemExit(f"Восстановите файл с паролем из резервной копии: {password_file}")
    if not (data / "PG_VERSION").exists():
        if not password_file.exists():
            password_file.write_text(secrets.token_hex(24), encoding="ascii")
        initialize_database(bin_dir, data, password_file)
    db_port = port()
    # PostgreSQL работает отдельно от консоли, чтобы остановкой управлял pg_ctl.
    run(
        *ctl,
        "-l",
        log,
        "-o",
        f"-h 127.0.0.1 -p {db_port}",
        "-w",
        "start",
    )
    started_pid = postgres_pid(data)
    try:
        password = password_file.read_text(encoding="ascii").strip()
        with psycopg.connect(
            host="127.0.0.1",
            user="planner",
            password=password,
            dbname="postgres",
            port=db_port,
            autocommit=True,
            connect_timeout=8,
        ) as db:
            if db.execute("SELECT 1 FROM pg_database WHERE datname='planner'").fetchone() is None:
                db.execute("CREATE DATABASE planner")
        yield f"postgresql+psycopg://planner:{password}@127.0.0.1:{db_port}/planner"
    finally:
        stop_database(ctl, data, started_pid)


def launch(home, bin_dir, stop_requested):
    env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    http_port = 8000
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", http_port))
        except OSError:
            http_port = port()
    url = f"http://127.0.0.1:{http_port}/"
    if stop_requested():
        return
    with local_database(home, bin_dir) as url_db:
        if stop_requested():
            return
        env["DATABASE_URL"] = url_db
        run(
            sys.executable,
            "-m",
            "alembic",
            "upgrade",
            "head",
            env=env,
        )
        marker = home / "planner-desktop-db" / "demo.done"
        if not marker.exists():
            run(
                sys.executable,
                "-m",
                "app.seed",
                env=env,
            )
            marker.touch()
        if stop_requested():
            return
        web = None
        try:
            web = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "app.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(http_port),
                    "--no-access-log",
                ],
                env=env,
            )
            with requests.Session() as client:
                client.trust_env = False
                for _ in range(90):
                    if stop_requested():
                        return
                    if web.poll() is not None:
                        raise SystemExit("Сервер неожиданно завершил работу.")
                    try:
                        r = client.get(url + "health", timeout=1)
                        r.raise_for_status()
                        print("Планер доступен по адресу", url, flush=True)
                        break
                    except requests.RequestException:
                        time.sleep(0.4)
                else:
                    raise SystemExit("Сервер не ответил вовремя.")
            if "--verify" in sys.argv or stop_requested():
                return
            print("Планер запущен. Для остановки нажмите Ctrl+C в этом окне.", flush=True)
            webbrowser.open_new_tab(url)
            while not stop_requested() and web.poll() is None:
                time.sleep(0.2)
        finally:
            stop_web(web, stop_requested())


if __name__ == "__main__":
    try:
        main()
    except requests.RequestException as exc:
        sys.exit(f"Ошибка загрузки PostgreSQL. Проверьте подключение к сети. {exc}")
    except psycopg.Error as exc:
        sys.exit(f"Не удалось подключиться к локальной базе PostgreSQL. {exc}")
    except subprocess.CalledProcessError as exc:
        sys.exit(f"Ошибка выполнения {exc.cmd[0]} (код {exc.returncode}).")
    except KeyboardInterrupt:
        sys.exit("Запуск отменён.")
