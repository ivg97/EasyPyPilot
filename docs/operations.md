# Эксплуатация EasyPyPilot

## Установка

```bash
cd /home/ivg/projects/my/EasyPyPilot
./scripts/install.sh
```

Скрипт делает:

1. `uv sync` и компиляцию каталогов переводов;
2. создание `~/easypypilot/` и `~/.config/easypypilot/` (`bootstrap.yaml`, `env` с правами 600);
3. `easypypilot db init` (миграции Alembic);
4. рендер systemd user-юнитов и `daemon-reload`;
5. включение таймера ночного бэкапа и `enable-linger`.

После установки заполни токены в `~/.config/easypypilot/env`, настрой YouGile и проекты (команды скрипт печатает в конце), затем:

```bash
systemctl --user enable --now easypypilot easypypilot-http
```

## Сервисы

| Юнит | Назначение |
|---|---|
| `easypypilot.service` | worker: опрос YouGile, выполнение задач, ответы на вопросы |
| `easypypilot-http.service` | локальная панель, `/healthz`, `/metrics` на `127.0.0.1:9101` |
| `easypypilot-backup.service` + `.timer` | ночной бэкап БД в 04:00 с хранением 7 копий |

Логи: `journalctl --user -u easypypilot -f` и `~/easypypilot/logs/easypypilot.jsonl`.

## Бэкапы

`scripts/backup_db.py` использует online backup API SQLite (безопасно при работающем worker):

```bash
uv run python scripts/backup_db.py \
  --db ~/easypypilot/data/easypypilot.db \
  --backup-dir ~/easypypilot/backups --keep 7
```

Восстановление: остановить сервисы, скопировать нужный файл в `data/easypypilot.db`, запустить `easypypilot db init` (применит миграции) и сервисы.

## Опции карточки YouGile

В разделе «Дополнительно» можно управлять поведением задачи:

| Строка | Действие |
|---|---|
| `- ветка от: <branch>` | база для ветки и цель MR |
| `- использовать ветку <branch>` | работать в detached worktree от указанной ветки без коммитов |
| `- коммиты не делать` | не коммитить; результат сохраняется патчем |
| `- не пушить` | не выполнять push и не создавать MR |
| `- перенос: auto` | применить патч в основной чекаут проекта (требует `permissions.apply_patch=true`) |

`permissions.apply_patch` по умолчанию `false`: карточка сама по себе не может писать в твой чекаут. Включить:

```bash
easypypilot config set permissions.apply_patch true
```

Перенос выполняется только если основной чекаут стоит на целевой ветке и патч применяется без конфликтов; коммит после переноса не создаётся.

## Мониторинг

`/metrics` отдаёт Prometheus-метрики: задачи по состояниям, запуски агентов, длительность, вопросы, outbox, очередь, занятые слоты, бюджет по провайдерам.

Пример `prometheus.yml`:

```yaml
scrape_configs:
  - job_name: easypypilot
    static_configs:
      - targets: ["127.0.0.1:9101"]
```

Примеры алертов:

```yaml
- alert: EasyPyPilotBudgetLow
  expr: easypypilot_budget_remaining_usd < 10
  for: 10m
- alert: EasyPyPilotOutboxStuck
  expr: easypypilot_outbox_pending > 20
  for: 15m
```

Веб-панель: `http://127.0.0.1:9101/` (по умолчанию RU, `?lang=en` — EN). Панель слушает только localhost; отдельной авторизации в MVP нет.

## Docker-изоляция проверок

`sandbox.enabled: true` в настройках БД запускает команды проверок проекта (`pytest`, `ruff` и т.п.) в одноразовом контейнере:

- монтируется только worktree задачи в `/workspace`;
- домашний каталог и секреты не монтируются;
- ограничения `--memory`, `--cpus`, настраиваемая сеть;
- образ задаётся `sandbox.image` (должен содержать зависимости проекта).

Сами CLI-агенты (Codex/OpenCode/Qwen) пока запускаются на хосте: для их контейнеризации нужен образ с установленными CLI и авторизацией. Это следующий шаг после проверки панели.

## Обновление

```bash
cd /home/ivg/projects/my/EasyPyPilot
git pull
uv sync
make locales
uv run easypypilot db init   # применит новые миграции
systemctl --user restart easypypilot easypypilot-http
```

## Часовой пояс

Все отчёты и панель используют `Europe/Moscow` (`ui.timezone`), в БД хранится UTC.
