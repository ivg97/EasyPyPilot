# AGENTS.md

Правила для агентов, работающих над EasyPyPilot.

## Что это за проект

EasyPyPilot — локальный автономный AI-разработчик: получает задачи из YouGile,
выполняет их coding-агентами в git worktree, проверяет тестами и ревью,
готовит ветку и merge request. Спецификация: `docs/spec.md`.

## Железные правила

- **Никогда не трогай запущенную копию и runtime-каталог `/home/ivg/easypypilot`**,
  если задача явно не про это. Работай только в своём worktree.
- Не выполняй merge, deploy, не ходи в production.
- Не коммить секреты. Токены живут в `~/.config/easypypilot/env`.
- Перед завершением задачи: `make check` должен быть зелёным.
- Не меняй несвязанные с задачей файлы.

## Команды

```bash
uv sync          # зависимости
make check       # locales + ruff + mypy + pytest
make test        # только тесты
make fmt         # форматирование
```

## Архитектура

- `domain` — чистая логика без IO.
- `application` — сценарии и конвейер.
- `infrastructure` — адаптеры (YouGile, Telegram, агенты, git, storage).
- `interfaces` — CLI, worker, HTTP.
- Настройки в рантайме читаются из БД, а не из YAML.
