# EasyPyPilot

Локальный автономный AI-разработчик: получает задачи из YouGile, выполняет их
coding-агентами в git worktree, проверяет тестами и ревью, готовит ветку и
merge request.

Полная спецификация: [`docs/spec.md`](docs/spec.md).

## Быстрый старт

```bash
uv sync
make check                     # ruff + mypy + pytest (148 тестов)

uv run easypypilot db init     # создать БД в ~/easypypilot/data
uv run easypypilot doctor      # проверить окружение
uv run easypypilot config list
```

Runtime-данные (БД, артефакты, worktrees) живут отдельно от кода:
`~/easypypilot/`. Bootstrap-конфиг: `~/.config/easypypilot/bootstrap.yaml`
(см. `config/bootstrap.example.yaml`), секреты: `~/.config/easypypilot/env`
(см. `.env.example`).

## Статус

- [x] **M0. Фундамент**: домен и состояния, БД + миграции, настройки в БД,
      логи/метрики/health, i18n RU/EN, CLI.
- [x] M1. Выполнение задачи на себе (ядро; живой пилот ожидает токен YouGile)
- [x] M2. Ревью и цикл исправлений
- [x] M3. Диалог
- [x] M4. Мультирепозиторий
- [x] M5. Роутер и агенты
- [x] M6. Память и статистика
- [x] M7. Эксплуатация: systemd, установка, бэкапы, панель, Docker-изоляция проверок

Живой пилот M1 ожидает токен YouGile и реальный запуск Codex.
