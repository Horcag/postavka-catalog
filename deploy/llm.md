# Извлечение фактов через LangGraph и Luna AI

Фоновый и ручной обогатитель сначала ищет данные на страницах сайта поставщика по правилам. Затем агент на базе **LangGraph** (`StateGraph`) передаёт до двенадцати пронумерованных фрагментов открытого текста в OpenAI-совместимый API модели **Luna** через официальный `openai` SDK с JSON Schema (`Pydantic v2`).

Агент состоит из графа `START -> extract -> validate -> (repair -> validate | END)`:
1. На шаге `extract` модель возвращает структурированный JSON `fields` (`source`, `field`, `value`, `quote`).
2. На шаге `validate` детерминированный валидатор проверяет, что `value` дословно входит в `quote`, а `quote` дословно входит в исходный фрагмент `source`.
3. При наличии дефектов граф делает ровно одну попытку исправления (`repair`) с оставшимся бюджетом токенов и повторно прогоняет `validate`.

## Подключение

Задайте переменные в закрытом окружении службы (`/etc/default/supplier-catalog`, права `0640`):

```sh
SUPPLIER_LLM_ENDPOINT=http://127.0.0.1:8318/v1
SUPPLIER_LLM_MODEL=gpt-6-luna
SUPPLIER_LLM_KEY=<секретный-ключ>
SUPPLIER_LLM_TIMEOUT=40
SUPPLIER_LLM_MAX_TOKENS=1600
```

Адаптер принимает только HTTPS-адреса или локальный loopback (`127.0.0.1` / `localhost`). Доступ к ручному запуску из веб-интерфейса закрыт авторизацией и ограничен суточной квотой на пользователя (`CATALOG_BUYER_DAILY_LLM_LIMIT`), а каждый запуск записывается в таблицу `llmauditlog`.
