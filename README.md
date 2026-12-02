# Поставка

Закрытый рабочий сервис для закупщика продуктов питания. Помогает искать и сравнивать оптовых поставщиков, проверять первоисточники каждого условия, вести личное избранное, статусы и заметки на сервере, а также автоматически проверять новых кандидатов из реестра выставки «Продэкспо» с помощью агента на LangGraph и Luna AI.

**[Открыть сервис](https://py-scripts-lab.ru/postavka/)** *(требуется логин и пароль)*

## Возможности

- **Закрытый доступ с ролями (`admin` / `buyer`)** — сервис и AI-прокси защищены авторизацией (подписанные `HttpOnly`-сессии и хеширование паролей Argon2 через `pwdlib`).
- **Каталог и сравнение условий** — фильтрация по категории, товару, городу поставщика, региону доставки, сортировка по наличию минимальной партии или цены, просмотр цитат первоисточника и прайс-листов PDF.
- **Личные заметки, избранное и статусы на сервере** — у каждого пользователя своя независимая база избранных поставщиков, списка сравнения, статусов (`В шорт-листе`, `Запросили прайс`, `Не подошёл`) и заметок в SQLite (WAL) через `SQLModel`.
- **Поиск новых производителей («Продэкспо») + AI-проверка** — серверный поиск по реестру участников выставки и запуск проверки сайта через агентный пайплайн **LangGraph + OpenAI SDK (GPT-6 Luna)** с обязательной сверкой каждой цитаты с исходной страницей и суточными квотами на пользователя.
- **Админ-панель** — встроенный интерфейс управления пользователями, квотами, ручным запуском обновлений и журналом вызовов Luna AI (токены, статусы, задержка), плюс защищённая админка БД **SQLAdmin** (`/db-admin`).

## Стек и архитектура

### Backend (Python 3.12, `uv`)
- **Управление проектом и качество**: `uv` (`pyproject.toml`, `uv.lock`), `ruff` (линтинг и форматирование), `ty` (статическая типизация), `pytest` (101 тест).
- **API и данные**: `FastAPI`, `Uvicorn`, `Pydantic v2`, `pydantic-settings`, `SQLModel` (SQLAlchemy 2 + SQLite WAL), `SQLAdmin`.
- **Безопасность**: `pwdlib[argon2]`, `itsdangerous` (подписанные cookie-сессии), квоты и аудит вызовов LLM.
- **Сбор и AI-обогащение**: `LangGraph`, `OpenAI Python SDK`, `BeautifulSoup4` + `lxml`, `pypdf`, `httpx`.

### Frontend (React 19 + TypeScript + FSD v2.1)
- **Сборка и UI**: `Vite`, `React 19`, `TypeScript` (strict), `Tailwind CSS v4`, `TanStack Query`, `Lucide React`, самохостируемый шрифт `Golos Text`.
- **Архитектура**: Feature-Sliced Design v2.1 (`src/app`, `src/pages`, `src/features`, `src/entities`, `src/shared`), валидируемая официальным линтером **Steiger** (`npm run lint:fsd`).

## Локальный запуск

Требуются Python 3.12+, `uv` и Node.js 22+.

```sh
# 1. Собрать фронтенд
cd frontend && npm ci && npm run build && cd ..

# 2. Установить Python-зависимости через uv
uv sync

# 3. Задать стартовые учётные записи и запустить сервер
export CATALOG_ADMIN_USERNAME=admin
export CATALOG_ADMIN_PASSWORD=change-me-admin
export CATALOG_DEMO_USERNAME=reviewer
export CATALOG_DEMO_PASSWORD=change-me-reviewer
uv run uvicorn server.app:app --host 127.0.0.1 --port 8080
```

Локальный интерфейс откроется на `http://127.0.0.1:8080/`, SQLAdmin доступен администратору на `http://127.0.0.1:8080/db-admin/`.

Для подключения агента Luna AI задайте в окружении `SUPPLIER_LLM_ENDPOINT`, `SUPPLIER_LLM_MODEL` (например, `gpt-6-luna`) и `SUPPLIER_LLM_KEY`. Подробности — в [deploy/README.md](deploy/README.md).

## Проверки качества

```sh
# Python: форматирование, линтинг, типизация и тесты
uv run ruff format --check server scripts tests
uv run ruff check server scripts tests
uv run ty check server scripts tests
uv run pytest -v

# Frontend: TypeScript, FSD-линтер Steiger и production-сборка
cd frontend
npm run typecheck
npm run lint:fsd
npm run build
```
