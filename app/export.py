"""Консольный клиент. Получает задачи по HTTP и безопасно сохраняет JSON."""

import argparse
import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TextIO

import requests


@contextmanager
def atomic_write(path: Path) -> Iterator[TextIO]:
    path.parent.mkdir(parents=True, exist_ok=True)
    file = NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False)
    temporary = Path(file.name)
    try:
        with file:
            yield file
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def fetch_tasks(client: requests.Session, base_url: str) -> list[dict]:
    items = []
    while True:
        response = client.get(
            f"{base_url.rstrip('/')}/api/tasks",
            params={"offset": len(items), "limit": 100, "scope": "all"},
            timeout=10,
        )
        response.raise_for_status()
        page = response.json()
        items.extend(page["items"])
        if len(items) >= page["total"] or not page["items"]:
            return items


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--out", type=Path, default=Path("exports/tasks.json"))
    args = parser.parse_args()
    try:
        with requests.Session() as client:
            rows = fetch_tasks(client, args.url)
        with atomic_write(args.out) as file:
            json.dump(rows, file, ensure_ascii=False, indent=2)
    except (requests.RequestException, OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"Не удалось сохранить задачи: {exc}\n")
    for row in sorted(rows, key=lambda item: item["title"].casefold())[:5]:
        print(f"#{row['id']}  {row['title'][:60]}")
    print(f"Сохранено задач: {len(rows)} → {args.out}")


if __name__ == "__main__":
    main()
