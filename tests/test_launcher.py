import os
from pathlib import Path
from unittest.mock import patch

import pytest

import planner_desktop as desktop


def test_install_retries_temporary_windows_lock(tmp_path):
    busy = PermissionError()
    busy.winerror = 5
    with (
        patch.object(Path, "rename", side_effect=[busy, None]) as rename,
        patch.object(desktop.time, "sleep") as sleep,
    ):
        desktop.finish_install(tmp_path / "native", tmp_path / "postgres")
    assert rename.call_count == 2
    sleep.assert_called_once()


def test_install_reports_persistent_lock(tmp_path):
    busy = PermissionError()
    busy.winerror = 32
    with (
        patch.object(Path, "rename", side_effect=busy) as rename,
        patch.object(desktop.time, "sleep"),
        pytest.raises(PermissionError),
    ):
        desktop.finish_install(tmp_path / "native", tmp_path / "postgres")
    assert 1 < rename.call_count <= 10


def test_reject_corrupt_package(tmp_path):
    archive = tmp_path / "postgres.tgz"
    archive.write_bytes(b"partial download")
    with pytest.raises(SystemExit, match="Контрольная сумма"):
        desktop.unpack_postgres(archive, tmp_path)


@pytest.mark.parametrize("pid", [None, 42])
def test_stop_skips_missing_or_replaced_postgres(tmp_path, pid):
    if pid:
        (tmp_path / "postmaster.pid").write_text(str(pid))
    with patch.object(desktop.subprocess, "run") as run:
        desktop.stop_database(["pg_ctl"], tmp_path, 17)
        run.assert_not_called()


def test_stop_tolerates_concurrent_shutdown(tmp_path):
    with (
        patch.object(desktop, "postgres_pid", side_effect=[17, None]),
        patch.object(desktop.subprocess, "run") as run,
    ):
        run.return_value.returncode = 1
        desktop.stop_database(["pg_ctl"], tmp_path, 17)
        assert run.call_args.args[0] == ["pg_ctl", "-m", "fast", "-w", "stop"]


def test_report_real_stop_error(tmp_path):
    (tmp_path / "postmaster.pid").write_text("17")
    with patch.object(desktop.subprocess, "run") as run:
        run.return_value.returncode = 1
        run.return_value.stdout = run.return_value.stderr = b""
        with pytest.raises(SystemExit, match="Не удалось остановить"):
            desktop.stop_database(["pg_ctl"], tmp_path, 17)


def test_existing_database_without_password_is_untouched(tmp_path):
    data = tmp_path / "planner-desktop-db"
    data.mkdir()
    (data / "PG_VERSION").write_text("17")
    with patch.object(desktop, "run") as run:
        with pytest.raises(SystemExit, match="паролем"), desktop.local_database(tmp_path, tmp_path):
            pytest.fail("База без пароля не должна запускаться")
        run.assert_not_called()
        assert not (tmp_path / "planner-desktop.pass").exists()


def test_shutdown_after_startup_failure(tmp_path):
    data = tmp_path / "planner-desktop-db"
    data.mkdir()
    (data / "PG_VERSION").write_text("17")
    (tmp_path / "planner-desktop.pass").write_text("test")
    with (
        patch.object(desktop, "postgres_pid", side_effect=[None, 23]),
        patch.object(desktop, "run"),
        patch.object(desktop.psycopg, "connect", side_effect=RuntimeError("test error")),
        patch.object(desktop, "stop_database") as stop,
        pytest.raises(RuntimeError, match="test error"),
        desktop.local_database(tmp_path, tmp_path),
    ):
        pytest.fail("Ожидалась ошибка подключения")
    stop.assert_called_once_with([tmp_path / "pg_ctl.exe", "-D", data], data, 23)


def test_first_run_on_incompatible_windows_path(tmp_path, monkeypatch):
    common = tmp_path / "common"
    common.mkdir()
    monkeypatch.setenv("ProgramData", str(common))
    profile = tmp_path / "ТАТЬЯНА"
    profile.mkdir()
    (profile / "planner-desktop.pass").write_text("previous attempt")
    with patch.object(desktop, "native_path", return_value=False):
        actual = desktop.database_home(profile)
    assert actual.parent == common
    assert desktop.database_home(profile) == actual
    assert (profile / "planner-desktop.pass").read_text() == "previous attempt"
    actual.rmdir()
    with pytest.raises(SystemExit, match="Папка базы недоступна"):
        desktop.database_home(profile)


def test_no_fallback_over_existing_database(tmp_path):
    data = tmp_path / "planner-desktop-db"
    data.mkdir()
    (data / "PG_VERSION").write_text("17")
    with (
        patch.object(desktop, "native_path", return_value=False),
        pytest.raises(SystemExit, match="существующей"),
    ):
        desktop.database_home(tmp_path)
    assert not (tmp_path / "postgres-location.txt").exists()


def test_initdb_error_logged(tmp_path):
    with patch.object(desktop.subprocess, "run") as run:
        run.return_value.returncode = 1
        run.return_value.stdout = b""
        run.return_value.stderr = b"FATAL: could not initialize database"
        with pytest.raises(SystemExit, match="planner-desktop.log"):
            desktop.initialize_database(tmp_path, tmp_path / "data", tmp_path / "secret.pass")
    assert "FATAL: could not initialize database" in (tmp_path / "planner-desktop.log").read_text(
        encoding="utf-8"
    )


@pytest.mark.skipif(
    os.name != "nt" or not Path("build/postgres.tgz").is_file(),
    reason="Windows с пакетом PostgreSQL после сборки",
)
def test_windows_unicode_profile(tmp_path, monkeypatch):
    # pytest создаёт закрытый каталог, а системный ProgramData доступен
    # текущей учётной записи и после сброса прав администратора.
    desktop.allow_postgres_user(tmp_path)
    monkeypatch.setenv("ProgramData", str(tmp_path))
    profile = tmp_path / "ТАТЬЯНА" / "AppData" / "Local" / "Planner"
    profile.mkdir(parents=True)
    (profile / "planner-desktop.pass").write_text("test-only")
    home = desktop.database_home(profile)
    binary = desktop.install_postgres(home, Path("build/postgres.tgz"))
    for attempt in range(2):
        assert desktop.database_home(profile) == home
        with desktop.local_database(home, binary) as url:
            with desktop.psycopg.connect(url.replace("postgresql+psycopg", "postgresql")) as conn:
                if not attempt:
                    conn.execute("CREATE TABLE sample (title text)")
                    conn.execute("INSERT INTO sample VALUES ('Проверка')")
                assert conn.execute("SELECT title FROM sample").fetchone() == ("Проверка",)
        assert not desktop.postgres_pid(home / "planner-desktop-db")
