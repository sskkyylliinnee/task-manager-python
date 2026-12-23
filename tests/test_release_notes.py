import pytest

from desktop_controls import newer_release
from release_notes import description, plan, read_changes

HISTORY = """# История
## 8.3 — Установка
- Повторить
## 8.2 — Запуск
- Исправить
"""


def published(tag, name="", body=""):
    return dict(id=1, tag_name=tag, name=name, body=body, draft=False, prerelease=False)


def test_fix_versions_independent_of_ci(monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", "user/planner")
    entries = read_changes(HISTORY)
    title, notes = description(entries, "8.3", "build-13-1")
    assert "8.3" in title and "после 8.2" in notes and "Повторить" in notes
    before = published("build-12-1")
    assert plan(entries, [before])[1]
    edits, create = plan(entries, [published("build-13-1", title, notes), before])
    assert not create and len(edits) == 1
    assert "8.2" in edits[0][1]
    future = read_changes("## 8.4 — Тест\n- Изменение\n" + HISTORY)
    assert not plan(
        future, [published("build-17-1", "Планер 8.4 — Тест"), published("build-13-1"), before]
    )[1]


@pytest.mark.parametrize("text", ["", HISTORY * 2, "## 8.4 — Без изменений\n"])
def test_require_unique_version_and_notes(text):
    with pytest.raises(ValueError):
        read_changes(text)


def test_updater_keeps_original_asset_url():
    item = published("build-13-1", "Планер 8.3 — Установка")
    url = "https://github.com/sskkyylliinnee/task-manager-python/releases/download/build-13-1/Planner.exe"
    item["assets"] = [
        dict(name="Planner.exe", browser_download_url=url, size=1, digest="sha256:" + "0" * 64)
    ]
    update = newer_release(item, {"tag": "build-8-1"})
    assert update.version == "8.3" and update.tag == "build-13-1" and update.url == url
    assert newer_release(item, {"tag": "build-13-1"}) is None
