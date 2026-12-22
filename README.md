# Планер · менеджер задач

[![CI/CD](https://github.com/sskkyylliinnee/task-manager-python/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/sskkyylliinnee/task-manager-python/actions/workflows/ci.yml)
[Скачать релиз](https://github.com/sskkyylliinnee/task-manager-python/releases/latest)

Планер помогает распределить задачи по проектам и увидеть, что нужно закончить сегодня.
Карточку можно перетащить в другую колонку, открыть для редактирования или отметить выполненной в режиме списка.
Поиск работает по названию и описанию. Клавиша `/` переводит фокус в строку поиска.

![Доска с тремя проектами, сроками и приоритетами](docs/board.png)

## Быстрый запуск

Понадобятся Git и работающий Docker с Compose v2 и Linux-контейнерами. На Windows запустите Docker Desktop и выполните в PowerShell

```powershell
git clone https://github.com/sskkyylliinnee/task-manager-python.git
cd task-manager-python
.\start.ps1
docker compose exec web python -m app.seed
```

Скрипт создаёт локальный `.env` со случайным паролем, только если файла ещё нет. Команда `seed` необязательна. Она добавляет 10 задач в три проекта и при повторном запуске пропускает существующие пары «проект и название».

Для Linux, macOS или ручного запуска скопируйте `.env.example` в `.env`, задайте собственный непустой `POSTGRES_PASSWORD` и выполните из корня проекта

```sh
docker compose up --build -d --wait
docker compose exec web python -m app.seed
```

- [Открыть Планер](http://127.0.0.1:8000/) · [Swagger UI](http://127.0.0.1:8000/docs) · [Проверить подключение к БД](http://127.0.0.1:8000/health)
- `docker compose logs -f web` показывает журнал. После старта контейнера миграции применяются автоматически до приёма запросов.
- `docker compose down` останавливает сервисы, том `planner_data` сохраняется. Повторный запуск — `docker compose up -d --wait`.
- База не публикует порт на хосте. Это личная доска без регистрации и разграничения прав. По умолчанию сайт доступен только на этом компьютере.

## Как проверить работу

1. Создайте проект кнопкой «+» рядом с заголовком «Проекты».
2. Добавьте задачу с высоким приоритетом и вчерашним сроком. Она появится в разделе «Просрочено».
3. Откройте карточку, перенесите срок на сегодня и переведите её в работу. Проверьте раздел «Сегодня».
4. В разделе «Все задачи» перетащите её в «Выполнено». Обновите страницу и проверьте прогресс.
5. Переключитесь на список. Кнопка с галочкой возвращает завершённую задачу в колонку «К выполнению». Для удаления откройте карточку и подтвердите действие.

Срок — календарная дата включительно. Рабочий часовой пояс задаётся через `APP_TIMEZONE`, по умолчанию `Europe/Moscow`. Сегодняшние и просроченные задачи учитываются только до завершения. Счётчики в меню относятся ко всей базе. Поиск и приоритет меняют текущую выборку.

## Хранилище и модель данных

- PostgreSQL 17 хранит задачи и проекты в постоянном томе. Транзакции нужны для согласованного создания связанных записей и отката при ошибке.
- В `projects` обязательны название и цвет. Название уникально с учётом регистра, цвет ограничен списком.
- В `tasks` хранятся название, описание, статус, приоритет, дата создания и необязательный срок.
- Один проект объединяет много задач. Внешний ключ `tasks.project_id` допускает NULL. При удалении проекта на уровне БД задачи остаются.
- Типы, NOT NULL, UNIQUE, CHECK и внешний ключ контролирует PostgreSQL. Pydantic проверяет входные данные, длины и допустимость пустых значений.
- Изменения одной задачи выполняются в транзакции с блокировкой строки. Весь набор демонстрационных данных записывается одной транзакцией.
- Для страницы задач выполняются два SELECT. Первый считает записи, второй загружает задачи вместе с проектами через LEFT JOIN. Тест контролирует количество запросов.

### Индексы и миграции

| Индекс | Пример запроса |
| --- | --- |
| `ix_tasks_status_due_id` | `WHERE status = 'doing' ORDER BY due_date, id LIMIT 12` для одной колонки |
| `ix_tasks_due_id` | `WHERE due_date < CURRENT_DATE ORDER BY due_date, id` для отбора по сроку |
| `ix_tasks_project_id` | `WHERE project_id = 3` для всех задач проекта |

История в [migrations/versions](migrations/versions) идёт от первой таблицы задач (001) через статусы, сроки и приоритеты (002) к проектам (003).
Команда `docker compose run --rm web alembic upgrade head` разворачивает схему на пустой БД из Compose. При обычном запуске она уже встроена в Dockerfile.
Для проверки соответствия модели и схемы выполните `docker compose exec web alembic check`.

## REST API

Ответы используют JSON. Успешный DELETE возвращает пустое тело. Интерактивные схемы и поля запросов доступны в [Swagger UI](http://127.0.0.1:8000/docs).

| Метод и путь | Результат |
| --- | --- |
| GET /api/tasks | 200, страница задач с проектами и признаком `overdue` |
| POST /api/tasks | 201, новая задача и заголовок Location |
| GET /api/tasks/{id} | 200, одна задача |
| PATCH /api/tasks/{id} | 200, изменённая задача. Для снятия срока передайте `{"due_date": null}` |
| DELETE /api/tasks/{id} | 204, задача удалена |
| GET /api/projects | 200, страница проектов |
| POST /api/projects | 201, новый проект |
| GET /api/stats | 200, текущая дата и счётчики |
| GET /health | 200, база и схема доступны |

Оба списка поддерживают `limit` от 1 до 100 и `offset` от 0. Ответ содержит `items`, `total`, `limit`, `offset`. Задачи отсортированы по сроку и ID, записи без срока идут в конце. Проекты отсортированы по ID.

Фильтры задач можно сочетать. Параметр `q` ищет подстроку, `project_id` выбирает проект, `due` принимает `today` или `overdue`. Допустимые статусы — `todo`, `doing`, `done`. Приоритеты — `low`, `medium`, `high`. Ошибки возвращают `detail`. Код 404 означает отсутствие задачи, 409 — повтор имени проекта, 422 — ошибку входных данных, 503 — сбой БД.

### Пример клиента на Python

```python
import requests

url = "http://127.0.0.1:8000/api/tasks"
with requests.Session() as client:
    result = client.post(url, json={"title": "Сдать проект", "priority": "high"}, timeout=5)
    result.raise_for_status()
    item = f"{url}/{result.json()['id']}"
    client.patch(item, json={"status": "doing"}, timeout=5).raise_for_status()
    print(client.get(url, params={"status": "doing", "limit": 5}, timeout=5).json())
    client.delete(item, timeout=5).raise_for_status()
```

Для выгрузки всех страниц в локальный JSON выполните

```sh
docker compose exec web python -m app.export
docker compose cp web:/srv/exports/tasks.json ./tasks.json
```

Клиент читает страницы по 100 задач и заменяет файл после успешной записи. Экспорт отражает последовательное чтение API. При параллельных изменениях страницы могут смещаться.

## Разработка без Docker и тесты

Понадобятся Python 3.12 и PostgreSQL 17. Создайте пустые базы `planner` и `planner_test` для своего пользователя PostgreSQL. В PowerShell из корня проекта выполните

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Впишите локальные `POSTGRES_USER`, `POSTGRES_DB` и `POSTGRES_PASSWORD` в `.env`. Для подключения к нестандартному порту можно вместо них указать `DATABASE_URL` с драйвером `postgresql+psycopg`. Эта переменная имеет приоритет при запуске вне Compose. Для работы с uv можно создать окружение через `uv venv --python 3.12` и установить зависимости через `uv pip install -r requirements-dev.txt`.

```powershell
alembic upgrade head
python -m app.seed
uvicorn app.main:app --reload
```

В отдельном терминале с активным окружением задайте `TEST_DATABASE_URL` для пустой тестовой базы. Можно добавить эту переменную в локальный `.env` и загрузить её перед тестами следующими командами. Используйте адрес вида `postgresql+psycopg://user:password@localhost:5432/planner_test` со своими данными и URL-кодированием пароля.

```powershell
$env:TEST_DATABASE_URL = python -c "from dotenv import dotenv_values; print(dotenv_values('.env')['TEST_DATABASE_URL'])"
$env:DATABASE_URL = $env:TEST_DATABASE_URL
alembic upgrade head
alembic check
ruff check .
ruff format --check .
pytest -q
Remove-Item Env:DATABASE_URL
```

Тесты требуют суффикс `_test` у имени базы. Фикстура открывает отдельную транзакцию для каждого сценария и откатывает её после проверки. Проверяются CRUD, поиск, фильтры, границы сроков, ограничения БД, число запросов, повторный seed, откат при ошибке и сохранность экспорта.

## CI/CD

[GitHub Actions](.github/workflows/ci.yml) при каждом push и pull request устанавливает зависимости, выполняет Ruff, поднимает чистый PostgreSQL 17, применяет миграции и запускает pytest. Затем проверяет повторную загрузку данных, откат и повторное развёртывание схемы. Изолированная база CI доступна на loopback одноразового runner.

После успешной проверки push в `main`, включая слияние pull request, запускается сборка контейнера. Compose проверяет старт приложения на новой БД, затем GitHub Releases публикует образ Linux amd64. Для публикации используется временный `GITHUB_TOKEN` с правом записи только у задания release. Пароль контейнера генерируется на время проверки.

Чтобы запустить релиз, скачайте архив исходников и `planner-image.tar.gz` из одной сборки. Извлеките исходники и создайте `.env` по примеру. В каталоге с `compose.yaml` выполните

```sh
docker load -i planner-image.tar.gz
docker compose up -d --no-build --wait
```

При каждом старте контейнер применяет недостающие миграции и только затем запускает Uvicorn. Приложение использует один экземпляр web.

## Где применены темы курса

| Тема занятия | Пример в коде |
| --- | --- |
| 1. Окружение и запуск Python | Виртуальное окружение, версии в requirements, запуск модулей через `python -m` |
| 2. Условия и циклы | [export.py](app/export.py) читает страницы в цикле, [seed.py](app/seed.py) пропускает уже добавленные задачи |
| 3. Строки, списки и срезы | [api.py](app/api.py) обрабатывает запрос, [export.py](app/export.py) выводит первые пять названий длиной до 60 символов |
| 4. Словари и множества | [seed.py](app/seed.py) сопоставляет имена проектам и проверяет множество пар из названия задачи и ID проекта |
| 5. Функции и аннотации | [schemas.py](app/schemas.py) задаёт типы и обобщённую страницу, [export.py](app/export.py) использует функцию сортировки |
| 6. Файлы, JSON и исключения | [demo.json](app/demo.json), чтение через `with`, [atomic_write](app/export.py) с временным файлом и `finally` |
| 7. ООП | [models.py](app/models.py) объединяет данные задачи с методом `overdue`, схемы наследуют общие настройки |
| 8. Модули, HTTP и REST | [main.py](app/main.py) подключает маршруты, [export.py](app/export.py) работает как клиент requests с тайм-аутом |
| 10. SQL, SQLAlchemy, Alembic | [db.py](app/db.py) выдаёт сессию на запрос, [api.py](app/api.py) использует JOIN, агрегаты и транзакции |
| 11. Настройки, логи, тесты, Docker | [config.py](app/config.py), логирование в stdout, [фикстуры](tests/conftest.py), параметризация и моки, [Compose](compose.yaml) |
