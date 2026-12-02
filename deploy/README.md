# Развёртывание и эксплуатация сервера

Для запуска нужны Linux, Python 3.12+, `uv` и Node.js 22+ (для сборки фронтенда).

```sh
cd frontend && npm ci && npm run build && cd ..
uv sync
export CATALOG_STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/supplier-catalog"
export CATALOG_ADMIN_USERNAME=admin
export CATALOG_ADMIN_PASSWORD=change-me-admin
uv run python -m server.refresh --sources-only
uv run uvicorn server.app:app --host 127.0.0.1 --port 8080
```

## Хранение данных

В `CATALOG_STATE_DIR` (в продакшене `/var/lib/supplier-catalog`) лежат:
- `state.json` — атомарно обновляемый снимок базового каталога, реестра «Продэкспо» и журнала фоновых запусков (до 120 последних попыток). Пока первый сбор не выполнен, API читает стартовые снимки из `docs/data/`.
- `app.db` — база SQLite (WAL, `PRAGMA foreign_keys=ON`) с таблицами `user`, `usersuppliermark`, `customsupplier`, `hiddensupplier` и `llmauditlog`.
- `refresh.lock` — файловая блокировка (`flock`), защищающая от параллельного запуска фоновых сборщиков и ручной AI-проверки.

## Переменные окружения (`/etc/default/supplier-catalog`, права `0640`)

| Переменная | Назначение |
| --- | --- |
| `CATALOG_PORT` | Порт loopback-сервера Uvicorn (по умолчанию `8080`). |
| `CATALOG_STATE_DIR` | Каталог состояния (`state.json`, `app.db`). |
| `CATALOG_SESSION_SECRET` | Секрет подписи cookie-сессий (`itsdangerous`). Если не задан, генерируется автоматически в `CATALOG_STATE_DIR/.session_secret`. |
| `CATALOG_COOKIE_SECURE` | `1` за HTTPS reverse proxy. |
| `CATALOG_ADMIN_USERNAME` / `CATALOG_ADMIN_PASSWORD` | Стартовая учётная запись администратора (создаётся идемпотентно при первом запуске). |
| `CATALOG_DEMO_USERNAME` / `CATALOG_DEMO_PASSWORD` / `CATALOG_DEMO_DISPLAY_NAME` | Опциональная демо-учётная запись с ролью `buyer`. |
| `CATALOG_BUYER_DAILY_LLM_LIMIT` | Суточный лимит ручных AI-проверок на одного закупщика (по умолчанию `5`). |
| `SUPPLIER_LLM_ENDPOINT` / `SUPPLIER_LLM_MODEL` / `SUPPLIER_LLM_KEY` | Адрес OpenAI-совместимого прокси, имя модели (`gpt-6-luna`) и ключ (см. [deploy/llm.md](llm.md)). |

## Службы systemd

В папке `deploy/` лежат 5 user-юнитов:
- `supplier-catalog.service` — API и раздача собранного фронтенда (`frontend/dist`) на `127.0.0.1:${CATALOG_PORT}`.
- `supplier-catalog-refresh.{service,timer}` — обновление 9 базовых источников и реестра «Продэкспо» каждые 6 часов UTC.
- `supplier-catalog-promotion.{service,timer}` — почасовая проверка до 2 кандидатов из «Продэкспо» через LangGraph + Luna AI.

```sh
systemctl --user daemon-reload
systemctl --user enable --now supplier-catalog.service supplier-catalog-refresh.timer supplier-catalog-promotion.timer
```

## Reverse proxy (Nginx под подпутём `/postavka/`)

Nginx проксирует `GET HEAD POST PUT PATCH DELETE OPTIONS` с `proxy_pass_request_headers on;`, `proxy_read_timeout 120s;` и заголовком `X-Forwarded-Prefix: /postavka`, который `ForwardedPrefixMiddleware` использует для корректных ссылок и редиректов SQLAdmin под `/postavka/db-admin/`.

## HTTP API

### Публичные
- `GET /healthz` — готовность сервиса, статус auth и подключения Luna AI.
- `GET /api/auth/me`, `POST /api/auth/login`, `POST /api/auth/logout` — сессионная авторизация.

### Авторизованные (`buyer` и `admin`)
- `GET /api/catalog`, `GET /api/search` — каталог поставщиков (с учётом добавленных и скрытых админом).
- `GET /api/discovery`, `GET /api/discovery/search` — реестр «Продэкспо» (`q`, `category`, `city`, `level`, `has_website`, `limit`, `offset`).
- `GET /api/marks`, `PUT /api/marks/{supplier_id}`, `DELETE /api/marks/{supplier_id}`, `POST /api/marks/clear-comparison` — личные заметки, избранное, статусы и список сравнения пользователя.
- `POST /api/discovery/inspect` — проверка сайта кандидата через LangGraph + Luna AI с возвратом отчёта (5 критериев, URL, цитаты) и учётом суточной квоты.
- `GET /api/status` — счётчики каталога, расписание таймеров и история попыток.

### Только администратор (`admin`)
- `GET/POST /api/admin/users`, `PATCH/DELETE /api/admin/users/{id}` — управление пользователями и лимитами AI.
- `POST /api/admin/suppliers`, `DELETE /api/admin/suppliers/{id}`, `GET /api/admin/hidden-suppliers`, `POST /api/admin/suppliers/{id}/restore` — управление составом каталога.
- `GET /api/admin/llm-logs` — аудит вызовов Luna AI (пользователь, модель, токены, итог).
- `POST /api/admin/refresh?mode=promotion|sources` — ручной запуск фоновой очереди.
- `/db-admin/` — защищённая админка БД на базе **SQLAdmin**.
