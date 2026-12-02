# Сервер каталога

Для запуска нужны Linux, Python 3.11 или новее и доступ к открытым страницам источников. Выполните из корня проекта.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements/runtime.txt
export CATALOG_STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/supplier-catalog"
.venv/bin/python -m server.refresh
.venv/bin/python -m uvicorn server.app:app --host 127.0.0.1 --port 8080
```

Пока первый сбор не запущен, API читает сохранённые снимки из `docs/data/`. В интерфейсе видны даты их проверки. Последующие запуски читают один файл `state.json` в указанном каталоге состояния. Там сохраняются рабочие снимки, время последнего полностью успешного запуска и последние 120 попыток. Заблокированный повторный запуск возвращает код 75, не создавая второй попытки. Полный успех возвращает 0, частичное обновление или ошибка возвращают 1. При ошибке одного сборщика сервер продолжает отдавать предыдущий результат этого этапа, а успешный этап может опубликовать новые данные. Замену состояния читатели видят атомарно.

## Службы

Установите код и виртуальное окружение в `/opt/supplier-catalog` с правами чтения у отдельного пользователя `supplier-catalog`. Кодом владеет администратор. Создайте `/var/lib/supplier-catalog` с правами записи у этого пользователя. Поместите три unit-файла из этой папки в каталог конфигурации systemd пользователя. Включите запуск его user manager при загрузке через `loginctl enable-linger supplier-catalog`. Следующие команды выполняются от имени этого пользователя при доступном user bus.

```sh
systemctl --user daemon-reload
systemctl --user enable --now supplier-catalog.service supplier-catalog-refresh.timer
systemctl --user start supplier-catalog-refresh.service
systemctl --user list-timers supplier-catalog-refresh.timer
journalctl --user -u supplier-catalog-refresh.service
```

Таймер запускает сбор в 00, 06, 12 и 18 часов UTC. После простоя systemd выполняет один пропущенный запуск. Оба сборщика обходят только предусмотренные в коде источники и получают до семи минут каждый. Для диагностики периода и следующего запуска API читает свой таймер через `systemctl --user show`. Ответ кешируется на 30 секунд. При ручном запуске без таймера `schedule.nextAt` и `schedule.intervalHours` пусты.

Порт и разрешённые браузерные origin можно указать в `/etc/default/supplier-catalog` как `CATALOG_PORT=8080` и `CATALOG_CORS_ORIGINS=https://horcag.github.io`. Список дополнительных origin разделяется запятыми. Служба слушает только loopback. Публичный HTTPS reverse proxy направляет трафик на эту отдельную службу. На этом же origin интерфейс читает `./runtime-config.json` с `apiBase=./api`. Это также позволяет открыть приложение под отдельным путём за reverse proxy. При публикации отдельного статического сайта укажите полный HTTPS адрес API в его копии `runtime-config.json`.

## Запросы

| Путь | Результат |
| --- | --- |
| `GET /api/catalog` | Последний каталог в формате `{updatedAt,suppliers}`. |
| `GET /api/search` | Поиск по `q`, категории `category`, городу базы `city`, региону доставки `region` и товару `product`. Ответ содержит `updatedAt`, `suppliers`, `total`. |
| `GET /api/discovery` | Последний результат поиска кандидатов вместе со ссылками на источники. |
| `GET /api/discovery/search` | Серверный поиск по реестру. Поддерживаются `q`, `category`, `product`, `city`, уровень записи `level=index/profile`, `offset` и `limit` от 1 до 200. Результат содержит выбранную страницу и общее число совпадений. |
| `GET /api/status` | Текущие счётчики, даты, этапы последней попытки, до десяти недавних попыток и доступные данные таймера. |
| `GET /healthz` | Готовность обслуживать каталог. HTTP 503 при отсутствии рабочего каталога или ошибке чтения состояния. Результат обновления показан в `refreshState`. |

```sh
curl -G http://127.0.0.1:8080/api/search --data-urlencode 'product=томаты' --data-urlencode 'region=Москва'
curl http://127.0.0.1:8080/api/status
```
