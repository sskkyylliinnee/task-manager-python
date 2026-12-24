"""Описания GitHub Releases и версия следующего выпуска из CHANGELOG.md."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

# Уже опубликованные EXE сравнивают технические теги build-N-M.
LEGACY = {f"build-{i}-1": f"{i}.1" for i in range(1, 9)}
LEGACY.update({"build-12-1": "8.2", "build-13-1": "8.3", "build-15-1": "8.4"})
RELEASES = "repos/{owner}/{repo}/releases"


def release_order(version):
    major, minor, *patch = map(int, version.split("."))
    # Серия 0.x идёт после всех исторических бета-версий.
    return major == 0, major, minor, patch[0] if patch else 0


def read_changes(text):
    entries = {}
    for part in re.split(r"^## ", text, flags=re.MULTILINE)[1:]:
        heading, _, notes = part.partition("\n")
        heading = heading.removeprefix("Бета ")
        version, separator, title = heading.partition(" — ")
        beta = version in LEGACY.values()
        if not (
            (beta or re.fullmatch(r"0\.[1-9]\d*(?:\.[1-9]\d*)?", version))
            and separator
            and title.strip()
        ):
            raise ValueError(f"Проверьте заголовок выпуска {heading}")
        if not notes.strip().startswith("- "):
            raise ValueError(f"Добавьте список изменений для {version}")
        if version in entries:
            raise ValueError(f"Повторяющийся номер {version}")
        prefix = "Бета · " if beta else ""
        entries[version] = (f"{prefix}Планер {heading}", notes.strip())
    if not entries or list(entries) != sorted(entries, key=release_order, reverse=True):
        raise ValueError("Расположите выпуски от нового к старому")
    return entries


def description(entries, version, tag):
    versions = list(entries)
    previous = versions[versions.index(version) + 1 :]
    title, notes = entries[version]
    heading = f"Изменения после {previous[0]}" if previous else "Что вошло в первую версию"
    files = "Docker-образ для Linux x64"
    if release_order(version) >= release_order("7.1"):
        files = "`Planner.exe` для Windows x64 и " + files
    if release_order(version) >= release_order("0.2"):
        files = "Установщик `PlannerSetup.exe`, " + files
    repo = os.environ["GITHUB_REPOSITORY"]
    link = f"https://github.com/{repo}/blob/{tag}/README.md"
    footer = files + "." if version == "1.1" else f"{files}. [Инструкция по запуску]({link})"
    return title, f"## {heading}\n\n{notes}\n\n---\n\n{footer}"


def plan(entries, releases):
    edits = []
    published = set()
    for item in releases:
        if item["draft"] or item["prerelease"]:
            continue
        tag = item["tag_name"]
        match = re.match(r"(?:Бета · )?Планер (\d+\.\d+(?:\.\d+)?) — ", item["name"] or "")
        version = LEGACY.get(tag) or (match and match[1])
        if version not in entries or version in published:
            raise ValueError(f"Проверьте версию релиза {tag} в CHANGELOG.md")
        published.add(version)
        title, body = description(entries, version, tag)
        if title != item["name"] or body != (item["body"] or "").replace("\r\n", "\n").strip():
            edits.append((item["id"], title, body))
    missing = set(entries) - published
    if missing and (missing != {next(iter(entries))} or not next(iter(entries)).startswith("0.")):
        raise ValueError("Для публикации добавьте ровно одну новую версию в начало CHANGELOG.md")
    return edits, bool(missing)


def sync(entries):
    pages = subprocess.check_output(
        ["gh", "api", RELEASES + "?per_page=100", "--paginate", "--slurp"]
    )
    edits, publish = plan(entries, [r for page in json.loads(pages) for r in page])
    for release_id, title, body in reversed(edits):
        print(title)
        subprocess.run(
            [
                "gh",
                "api",
                "--method",
                "PATCH",
                f"{RELEASES}/{release_id}",
                "--input",
                "-",
                "--silent",
            ],
            input=json.dumps({"name": title, "body": body}).encode(),
            check=True,
        )
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as file:
        print(f"publish={str(publish).lower()}", file=file)
        print(f"version={next(iter(entries))}", file=file)


if __name__ == "__main__":
    entries = read_changes(Path("CHANGELOG.md").read_text(encoding="utf-8"))
    if sys.argv[1:] == ["sync"]:
        sync(entries)
    elif len(sys.argv) == 3 and sys.argv[1] == "create":
        tag = sys.argv[2]
        title, body = description(entries, next(iter(entries)), tag)
        subprocess.run(
            [
                "gh",
                "release",
                "create",
                tag,
                "planner-image.tar.gz",
                "PlannerSetup.exe",
                "Planner.exe",
                "--target",
                os.environ["GITHUB_SHA"],
                "--title",
                title,
                "--notes",
                body,
            ],
            check=True,
        )
    else:
        sys.exit("Укажите sync или create <тег>")
