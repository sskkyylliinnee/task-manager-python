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
    with pytest.raises(ValueError):
        plan(entries, [before])
    edits, create = plan(entries, [published("build-13-1", title, notes), before])
    assert not create and len(edits) == 1
    assert "8.2" in edits[0][1]
    future = read_changes("## 8.4 — Тест\n- Изменение\n" + HISTORY)
    assert not plan(
        future, [published("build-17-1", "Планер 8.4 — Тест"), published("build-13-1"), before]
    )[1]


def test_zero_series_and_legacy_prefix(monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", "user/planner")
    history = "## 0.1 — Новый выпуск\n- Настройки\n" + HISTORY
    entries = read_changes(history)
    old = [published("build-13-1"), published("build-12-1")]
    edits, create = plan(entries, old)
    assert create and all(title.startswith("Бета · Планер ") for _, title, _ in edits)
    title, notes = description(entries, "0.1", "build-16-1")
    assert title == "Планер 0.1 — Новый выпуск"
    assert "после 8.3" in notes and "Planner.exe" in notes
    existing = [published("build-16-1", title, notes), *old]
    assert not plan(entries, existing)[1]
    future = read_changes("## 0.2 — Далее\n- Изменения\n" + history)
    assert plan(future, existing)[1]
    assert "PlannerSetup.exe" not in notes
    assert "PlannerSetup.exe" in description(future, "0.2", "build-17-1")[1]
    with pytest.raises(ValueError):
        read_changes("## 9.1 — Далее\n- Ошибка\n" + history)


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


@pytest.mark.parametrize("version", ["0.2", "0.2.1"])
def test_installer_is_not_an_in_app_update(version):
    item = published("build-17-1", f"Планер {version} — Установщик")
    item["assets"] = [
        {
            "name": name,
            "browser_download_url": f"https://github.com/sskkyylliinnee/task-manager-python/releases/download/build-17-1/{name}",
            "size": 1,
            "digest": "sha256:" + "0" * 64,
        }
        for name in ("PlannerSetup.exe", "Planner.exe")
    ]
    update = newer_release(item, {"tag": "build-16-1", "version": "0.1"})
    assert update.version == version and update.url.endswith("/Planner.exe")
    assert not newer_release(item, {"tag": "build-17-1"})


def test_patch_release(monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", "user/planner")
    entries = read_changes("## 0.2.1 — Перенос\n- JSON\n## 0.2 — Установка\n- Папка")
    old = published("build-19-1", *description(entries, "0.2", "build-19-1"))
    assert plan(entries, [old]) == ([], True)
    title, body = description(entries, "0.2.1", "build-20-1")
    assert "после 0.2\n" in body
    assert plan(entries, [published("build-20-1", title, body), old]) == ([], False)
