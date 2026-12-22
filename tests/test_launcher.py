from unittest.mock import patch

import pytest

import planner_desktop as desktop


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
