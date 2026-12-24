import hashlib
import sys
import threading
from contextlib import nullcontext
from unittest.mock import Mock, patch

import pytest

from desktop_controls import (
    REPOSITORY,
    RUN_NAME,
    autostart,
    download,
    newer_release,
    replace_executable,
)

CONTENT = b"test program"
DIGEST = hashlib.sha256(CONTENT).hexdigest()


def release(tag="build-10-1"):
    return {
        "tag_name": tag,
        "published_at": "2026-02-01T10:00:00Z",
        "assets": [
            {"name": "planner-image.tar.gz"},
            {
                "name": "Planner.exe",
                "size": len(CONTENT),
                "digest": "sha256:" + DIGEST,
                "browser_download_url": f"https://github.com/{REPOSITORY}/releases/download/{tag}/Planner.exe",
            },
        ],
    }


def test_version_and_attempt_order():
    data = release()
    assert newer_release(data, {"tag": "build-9-5"}).tag == "build-10-1"
    assert newer_release(data, {"tag": "build-10-1"}) is None
    assert newer_release(data, {"tag": "build-11-1"}) is None
    assert newer_release(release("build-10-2"), {"tag": "build-10-1"}).tag == "build-10-2"
    assert newer_release(dict(data, prerelease=True), {"tag": "build-7-1"}) is None
    assert newer_release(data, {"tag": None, "built_at": 1}).tag == "build-10-1"
    assert newer_release(data, {"tag": None, "built_at": 2_000_000_000}) is None


@pytest.mark.parametrize(
    "change",
    [
        {"digest": None},
        {"size": 0},
        {"browser_download_url": "https://example.com/Planner.exe"},
        {"name": "unrelated.exe"},
    ],
)
def test_bad_release_metadata(change):
    data = release()
    data["assets"][1].update(change)
    with pytest.raises(ValueError):
        newer_release(data, {"tag": "build-9-1"})


def test_integrity_and_cancel(tmp_path):
    item = newer_release(release(), {"tag": "build-9-1"})
    response = Mock(url=item.url)
    stop = threading.Event()
    with patch("desktop_controls.requests.get", return_value=nullcontext(response)):
        values = []
        response.iter_content.return_value = [CONTENT[:5], CONTENT[5:]]
        download(item, tmp_path / "good", stop, values.append)
        assert values == [0, 90 * 5 // len(CONTENT), 90, 99, 100]
        assert (tmp_path / "good").read_bytes() == CONTENT
        for index, bad in enumerate([CONTENT[:-1], b"X" + CONTENT[1:], CONTENT + b"X"]):
            response.iter_content.return_value = [bad]
            values.clear()
            with pytest.raises(ValueError):
                download(item, tmp_path / str(index), stop, values.append)
            assert 100 not in values
        stop.set()
        with pytest.raises(InterruptedError):
            download(item, tmp_path / "cancel", stop)


def test_failed_restart_restores_original(tmp_path):
    exe = tmp_path / "Планер.exe"
    exe.write_bytes(b"old")
    new = tmp_path / "new"
    new.write_bytes(CONTENT)
    with patch("desktop_controls.subprocess.Popen", side_effect=OSError("test")) as start:
        with pytest.raises(ValueError):
            replace_executable(exe, new, "invalid")
        start.assert_not_called()
        with pytest.raises(OSError):
            replace_executable(exe, new, DIGEST)
        assert exe.read_bytes() == b"old"


def test_login_is_opt_in_and_scoped_to_executable(tmp_path):
    registry = Mock()
    key = object()
    registry.OpenKey.return_value = nullcontext(key)
    registry.CreateKeyEx.return_value = nullcontext(key)
    registry.QueryValueEx.side_effect = FileNotFoundError
    exe = tmp_path / "путь с пробелами" / "Планер.exe"
    with patch.dict(sys.modules, {"winreg": registry}):
        assert not autostart(exe)
        registry.SetValueEx.assert_not_called()
        assert autostart(exe, True)
        registry.SetValueEx.assert_called_once_with(key, RUN_NAME, 0, registry.REG_SZ, f'"{exe}"')
        registry.QueryValueEx.side_effect = None
        registry.QueryValueEx.return_value = (f'"{exe}"', registry.REG_SZ)
        assert autostart(exe)
        assert not autostart(tmp_path / "other.exe", False)
        registry.DeleteValue.assert_not_called()
        assert not autostart(exe, False)
        registry.DeleteValue.assert_called_once_with(key, RUN_NAME)
