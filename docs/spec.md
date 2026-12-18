# EasyPyPilot — спецификация и план реализации

**Версия:** 1.0 (draft) · **Дата:** 18.12.2026 · **Статус:** согласовано с владельцем продукта

---

## 1. Назначение

EasyPyPilot — локальный автономный AI-разработчик. Он следит за доской YouGile, берёт задачи в работу, выполняет их coding-агентами (Codex, OpenCode, Qwen), прогоняет тесты и ревью, готовит ветку и merge request, а отчитывается комментарием в YouGile и уведомлением в Telegram.

Владелец управляет процессом через доску: перетащил карточку в «К выполнению» — помощник начал работу; ответил на вопрос комментарием — продолжил; посмотрел MR — перенёс в «Готово» или «Доработку».

**Главная цель:** сократить личное участие владельца в подработке до 30–90 минут в день за счёт асинхронного выполнения задач, пока его нет за компьютером.

## 2. Метрики успеха

| Метрика | Цель |
|---|---|
| Личное время на задачи | ≤ 60–90 мин/день |
| Доля задач, дошедших до «На проверке» без вмешательства | ≥ 50% после месяца эксплуатации |
| Задачи без зелёных проверок в статусе «На проверке» | 0 |
| Автоматический merge/deploy | запрещён всегда |
| Восстановление после перезапуска ПК | без потери задач |

## 3. Границы

**Входит:** YouGile-интеграция, выполнение задач агентами, git worktrees, gitflow-ветки, проверки, AI-ревью, отчёты, Telegram, метрики/логи, бюджет, i18n RU/EN, работа с несколькими репозиториями.

**Не входит:** merge, deploy, доступ к production, работа с чужими задачами, автоматическое подключение платных провайдеров, замена владельца в бизнес-решениях.

## 4. Глоссарий

- **Задача (task)** — карточка YouGile + локальное состояние в БД.
- **Run** — один запуск агента с уникальным `run_id`.
- **Шаг (step)** — этап конвейера: triage, plan, implement, verify, review, fix, report.
- **Проект** — целевой git-репозиторий, над которым работает агент.
- **Workspace** — отдельный git worktree проекта для конкретной задачи.
- **Артефакт** — файл задачи (план, отчёт, лог агента).

## 5. Ключевые сценарии

1. Владелец оформляет карточку по шаблону и переносит её в «К выполнению».
2. EasyPyPilot проверяет задачу, находит репозитории, выбирает агента, создаёт ветку и worktree.
3. Агент реализует изменения, запускает проверки, исправляет ошибки, проходит независимое ревью.
4. При неоднозначности помощник задаёт вопрос (YouGile + Telegram), сохраняет состояние и берёт другую задачу.
5. По готовности: ветка запушена, MR/PR создан (или дана ссылка на сравнение), отчёт опубликован, карточка в «На проверке».
6. Владелец вечером принимает результат: «Готово» или «Доработка».

---

## 6. Архитектура

### 6.1 Принципы

- Гексагональная архитектура: `domain` не знает про IO, всё внешнее — через порты.
- Конвейер из независимых шагов; профиль конвейера выбирается по типу задачи.
- Всё состояние в SQLite (WAL) → перезапуск не теряет работу.
- Внешние действия (комментарии, Telegram, MR) через паттерн **outbox** → при обрыве сети ничего не теряется.
- Единственный источник настроек в рантайме — БД; в файлах только бутстрап и секреты.
- Агенты взаимозаменяемы; контекст передаётся файлами-артефактами, а не историей чата.

### 6.2 Слои

```
interfaces   → cli.py, worker.py, http/ (metrics, health, позже API для фронта)
application  → orchestrator, pipeline, steps/*, ports.py
domain       → task, states, events, question, budget, policies
infrastructure → yougile, telegram, agents, llm router, git/forge, storage, observability, i18n
```

### 6.3 Ключевые решения

| Решение | Обоснование |
|---|---|
| Один asyncio-процесс + SQLite WAL | простота; очередь и состояние в БД; без Redis/Celery |
| Конвейер шагов + профили в БД/коде | расширение без переписывания оркестратора |
| Адаптеры агентов через `CodingAgent` Protocol | Codex/OpenCode/Qwen заменяемы |
| `forge` с GitHub и GitLab | исходники на GitHub, целевые проекты — GitLab |
| Outbox-таблица | надёжная доставка при обрыве VPN/сети |
| Артефакты на задачу | дешёвая смена агента и восстановление после сбоя |
| Настройки в БД, секреты в env | гибкость без риска утечки через бэкап |

---

## 7. Домен

### 7.1 Состояния задачи

```
NEW → TRIAGED → QUEUED → PLANNING → IMPLEMENTING → VERIFYING → REVIEWING
                                  ▲                    │           │
                                  └────────── FIXING ◄─┴───────────┘
PLANNING/IMPLEMENTING/… → WAITING_ANSWER → (ответ) → продолжение
любое → PAUSED_OFFLINE (нет сети/VPN) → восстановление
финал: READY_FOR_REVIEW → ACCEPTED | NEEDS_REWORK → повтор
       BLOCKED | FAILED
```

### 7.2 Соответствие колонкам YouGile

| Колонка | Состояния |
|---|---|
| К выполнению | NEW (триггер забора) |
| В работе | QUEUED, PLANNING, IMPLEMENTING, VERIFYING, REVIEWING, FIXING |
| На уточнении | WAITING_ANSWER |
| На проверке | READY_FOR_REVIEW |
| Доработка | NEEDS_REWORK |
| Готово | ACCEPTED |
| Ошибка | BLOCKED, FAILED |
| DEV / PROD | только человек; агент не перемещает и не обрабатывает |

### 7.3 Политики

- Забирать только из «К выполнению», если нет стикера `hold`; исполнитель — владелец или пусто.
- Не более `max_parallel_tasks` (по умолчанию 2) в работе.
- Один открытый вопрос на задачу.
- Без интернета/VPN агентские шаги приостанавливаются, состояние сохраняется.
- Режимы автономности: `cautious` (согласование плана), `balanced` (дефолт: спрашивать только про бизнес-требования, публичные контракты, миграции БД), `autonomous`.
- Merge, deploy, production — запрещены на уровне разрешений.

---

## 8. Данные

### 8.1 Схема БД (SQLite, WAL, Alembic-миграции)

```
tasks          id, key, yougile_id, board_id, column_id, title, description_md,
               status, profile, task_type, priority, projects_json, budget_json,
               attempts, fix_attempts, round, paused_reason, version,
               created_at, updated_at, accepted_at
task_events    id, task_id, actor(human|agent|system), type, payload_json, ts
step_runs      id, task_id, run_id, step, attempt, status, agent, model,
               started_at, finished_at, error, tokens_in, tokens_out, cost_usd
agent_runs     id, task_id, step_run_id, agent, model, session_id,
               started_at, finished_at, exit_code, transcript_path
questions      id, task_id, run_id, text, status(open|answered), answer,
               channel, asked_at, answered_at
artifacts      id, task_id, run_id, kind, path, created_at
projects       name, path, forge(github|gitlab|local), remote_url,
               default_branch, develop_branch, strategy(gitflow|trunk),
               checks_json, allowed_providers_json, budget_json, enabled
agents         name, kind(codex|opencode|qwen), executable, enabled,
               default_model, cost_mode(free|subscription|api), limits_json
settings       key, scope(global|project|task), scope_id, value_json,
               updated_by, updated_at          -- UNIQUE(key, scope, scope_id)
settings_history  settings_id, old_value, new_value, updated_by, changed_at
usage          id, task_id, provider, model, tokens_in, tokens_out, cost_usd, ts
metrics_daily  date, name, labels_json, value
outbox         id, task_id, kind, payload_json, status, attempts,
               next_retry_at, last_error, created_at
```

### 8.2 Артефакты задачи

```
/home/ivg/easypypilot/artifacts/<task_key>/
├── task.md  repo_map.md  plan.md  progress.md  questions.md
├── test_report.md  review.md  report.md
└── runs/<run_id>/agent.log
```

### 8.3 Runtime-каталог

```
/home/ivg/easypypilot/
├── data/easypypilot.db (+ -wal, -shm)
├── workspaces/<task_key>/<project>/     # git worktrees
├── artifacts/<task_key>/...
├── memory/<project>/{architecture,conventions,decisions,known_issues}.md
├── logs/easypypilot.jsonl
└── backups/easypypilot-YYYYMMDD.db
```

---

## 9. Интеграции

### 9.1 YouGile

Одна общая доска «EasyPyPilot» на все проекты. Колонки: Входящие, К выполнению, В работе, На уточнении, На проверке, Доработка, Готово, Ошибка, DEV, PROD. Polling каждые 30–60 с, курсор в БД. Двусторонний обмен комментариями. Точные поля API проверяются в M1 через mapper-слой (домен не зависит от модели YouGile).

**Шаблон задачи** (парсится из описания):

```markdown
## Контекст
Зачем задача, как работает сейчас, ссылки на доки/тикеты/прошлые попытки.

## Требования
- ...

## Критерии приёмки
- [ ] ...

## Проект
tariff-service, auth-bot      # или auto

## Дополнительно
- тип: feature
- ветка от: develop
- бюджет: 5
- не трогать: миграции БД
```

**Протокол комментариев:** все сообщения агента начинаются с `🤖 EasyPyPilot · run:<id>`; типы: `▶ старт`, `📋 план`, `🧪 тесты`, `❓ Вопрос`, `✅ Готово к проверке`, `⚠️ Остановлено`. Ответом считается первый комментарий человека после вопроса.

### 9.2 Git и Forge

- Стратегия веток на проект: `gitflow` (feature/bugfix от `develop`, hotfix от `main`) или `trunk`.
- Ветка: `<prefix>/EPP-<yougile_id>-<slug>`, транслит, kebab-case, до 40 символов.
- `forge`: GitHub (PR) и GitLab (MR) через общий порт. При наличии токена создаётся PR/MR; без токена — push + ссылка на сравнение:
  - GitHub: `https://github.com/<owner>/<repo>/compare/<base>...<head>`
  - GitLab: `https://<host>/<group>/<repo>/-/compare/<base>...<head>`
- Агент не мержит и не удаляет ветки. Мультирепо-задача: одинаковое имя ветки в каждом репозитории, в отчёте список ссылок.

### 9.3 Агенты

| Агент | Режим | Роль |
|---|---|---|
| Codex CLI | подписка GPT Plus | сложные задачи, архитектура, отладка, мультирепо |
| OpenCode CLI | бесплатные модели (определим через `opencode models`) | простые правки, тесты, документация, классификация |
| Qwen Code | бесплатный | резерв |
| OpenRouter | платный API, лимит $100 | независимое ревью, резерв |

Единый интерфейс:

```python
class CodingAgent(Protocol):
    async def start(self, req: AgentRequest) -> RunHandle: ...
    async def resume(self, handle: RunHandle, answer: str) -> RunHandle: ...
    async def cancel(self, handle: RunHandle) -> None: ...
```

Запуск headless (`codex exec --json`, `opencode run`, `qwen -p`), парсинг событий, хранение `session_id`, таймауты, kill группы процессов, allowlist переменных окружения.

### 9.4 Telegram

Уведомления о старте/вопросе/готовности/сбое; команды `/tasks`, `/status`, `/pause`, `/resume`, `/logs`, `/review`, `/usage`, `/stop`, `/lang`. Бот принимает сообщения только от user ID владельца. Диалог — с M3.

---

## 10. Конвейер выполнения

| Шаг | Действия | Выход |
|---|---|---|
| triage | валидация шаблона, выбор проектов, проверка доступа/VPN/бюджета, классификация, профиль | task.md, repo_map.md |
| plan | агент исследует репо и пишет план | plan.md |
| implement | реализация, коммиты в ветку | diff, progress.md |
| verify | тесты, линт, типы из конфига проекта | test_report.md |
| review | независимая модель по рубрике | review.md + findings |
| fix | исправления по findings/тестам, до `max_fix_attempts` | обновлённый diff |
| report | отчёт, push, MR/PR или compare-ссылка, комментарий YouGile, Telegram | report.md, готово к приёмке |

Профили: `simple_fix` (triage → implement → verify → report), `feature` (полный с review/fix), `multi_repo` (полный, несколько проектов). Ограничители: `max_fix_attempts`, `max_task_minutes`, бюджет задачи, офлайн-пауза.

---

## 11. Роутер моделей

Вход: тип задачи, сложность, риск, проекты, доступность агентов, бюджет. Выход: агент + модель + причина решения (логируется).

Политика v1 (настройки в БД):
- классификация и анализ — бесплатная модель OpenCode;
- реализация по умолчанию — Codex; простые правки/тесты/доки — OpenCode;
- ревью — модель другого провайдера, чем исполнитель;
- при лимитах Codex — fallback на OpenCode с передачей артефактов;
- при исчерпании бюджета новые задачи не стартуют, текущие доводятся.

Политика задаётся JSON-правилами в БД и уточняется по статистике из `agent_runs`/`step_runs`.

---

## 12. Наблюдаемость

**Логи:** structlog JSON в stdout (journald) и `logs/easypypilot.jsonl` с ротацией; поля `task_id`, `run_id`, `step`, `agent`, `model`; redaction секретов; вывод агентов отдельно в `agent.log`.

**Метрики:** Prometheus-совместимый `/metrics` на `127.0.0.1:9101` + CLI `easypypilot stats`; дневные агрегаты в `metrics_daily`.

- продуктовые: lead time, активное время, вмешательства человека, вопросы и время ответа, успешность агентов, fix-attempts, findings ревью, rework, стоимость и токены;
- системные: очередь, занятые workers, outbox, ошибки/латентность интеграций, CPU/RAM/диск;
- бюджет: расход за месяц, остаток, по провайдерам.

**Health:** `easypypilot doctor` и `/healthz`: БД, YouGile, Telegram, бинарники агентов, диск, VPN-хост.

**Алерты в Telegram:** бюджет 80%/100%, серия падений, outbox застрял, диск < 10%, polling молчит.

---

## 13. Безопасность

- Агенты работают только в отдельных worktree; запущенная копия EasyPyPilot не изменяется.
- Нет sudo, нет production-кредов; запрет merge/deploy.
- Секреты только в `~/.config/easypypilot/env` (0600), не в БД и не в логах.
- `allowed_providers` на проект для корпоративного кода.
- Telegram — allowlist по user ID.
- Текст задачи считается недоверенным вводом (защита от prompt injection).
- Позже: Docker-изоляция worker'ов, ограничение сети.
- Git worktree — не песочница; изоляция достигается отдельным окружением и ограниченными правами.

---

## 14. i18n

Русский по умолчанию, английский переключается. Пользовательские строки (Telegram, комментарии YouGile, CLI, позже дашборд) — через каталоги `locales/{ru,en}` с символическими ключами и плюрализацией (gettext/Babel). Технические идентификаторы (метрики, поля БД, event-имена, логи) остаются на английском. Переключение: `ui.language` в БД, `--lang`, `EASYPYPILOT_LANG`, `/lang` в Telegram. Тест полноты каталогов в CI.

---

## 15. Конфигурация

- `~/.config/easypypilot/bootstrap.yaml`: путь к runtime-каталогу, DB, настройки сервиса.
- `~/.config/easypypilot/env`: секреты (YouGile, Telegram, GitHub, GitLab, OpenRouter).
- В БД: бюджет, проекты, агенты, разрешения, язык, режим автономности, лимиты, роутинг, маппинг колонок YouGile.
- Приоритет: задача (карточка) → проект → глобально → дефолты.
- Редактирование: CLI `easypypilot config`, Telegram `/config`, позже фронт; каждое изменение валидируется pydantic и пишется в историю.
- `config/*.example.yaml` — только импорт/экспорт, в рантайме не читаются.

Пример бюджета:

```yaml
budget:
  mode: global            # global | per_provider | hybrid
  monthly_limit_usd: 100
  per_provider: { openrouter: 80, other: 20 }
```

---

## 16. Технологический стек

Python 3.12, uv, FastAPI, aiogram 3, httpx, SQLAlchemy 2 + Alembic, pydantic/pydantic-settings, structlog, prometheus_client, psutil, pytest, ruff, mypy, gettext/Babel. Хранение — SQLite WAL. Эксплуатация — systemd (unit `easypypilot`), Docker для изоляции позже. Часовой пояс Europe/Moscow.

## 17. Структура репозитория

```
EasyPyPilot/
├── pyproject.toml  uv.lock  Makefile  README.md  AGENTS.md
├── .env.example  .gitignore  .pre-commit-config.yaml
├── config/{bootstrap.example.yaml, settings.example.yaml}
├── docs/{spec,architecture,yougile,configuration,security,roadmap}.md
├── locales/{ru,en}/LC_MESSAGES/
├── prompts/{plan,implement,review}.md
├── src/easypypilot/
│   ├── __main__.py  version.py
│   ├── config/{bootstrap,settings,service}.py
│   ├── domain/{task,states,events,question,budget,policies}.py
│   ├── application/{orchestrator,intake,pipeline,ports}.py
│   │   └── steps/{triage,plan,implement,verify,review,fix,report}.py
│   ├── infrastructure/
│   │   ├── trackers/yougile/{client,mapper}.py
│   │   ├── notifications/telegram/bot.py
│   │   ├── agents/{base,codex,opencode,qwen}.py
│   │   ├── llm/{registry,router}.py
│   │   ├── git/{workspaces,branch_strategy}.py
│   │   │   └── forge/{base,github,gitlab}.py
│   │   ├── storage/{db,models,repositories/,migrations/}
│   │   ├── observability/{logging,metrics,health}.py
│   │   └── i18n/translator.py
│   ├── interfaces/{cli,worker}.py
│   ├── interfaces/http/
│   └── web/                     # дашборд позже
├── tests/{unit,integration,contract,fixtures}/
└── scripts/{install.sh,easypypilot.service,backup.sh}
```

---

## 18. План реализации

Оценки — вечера после работы. После каждого этапа система работоспособна.

### M0. Фундамент (1–2 вечера)
- Инициализация репозитория, pyproject/uv, ruff, mypy, pytest, pre-commit, Makefile.
- `bootstrap` + `settings` сервис поверх БД (scope, приоритеты, история, валидация).
- Домен: `Task`, состояния, переходы с guard'ами + unit-тесты.
- Схема БД и Alembic-миграции (все таблицы раздела 8.1).
- Наблюдаемость: structlog с контекстом и redaction, скелет метрик, `/metrics`, `/healthz`.
- i18n: каталоги ru/en, тест полноты.
- CLI: `easypypilot doctor`, `config get/set/list`, `db init`.

**DoD:** `make check` зелёный; `doctor` проверяет конфиг, БД, бинарники агентов, git, диск; метрики отвечают; пример JSON-лога в отчёте этапа.

### M1. Выполнение задачи на себе (2–3 вечера)
- YouGile-клиент (ретраи, пагинация), mapper, poller с курсором, маппинг колонок.
- Парсер шаблона задачи, intake, outbox-диспетчер.
- Workspace manager: worktree, gitflow-ветки, lock'и, очистка.
- Forge-адаптеры GitHub и GitLab (токен → PR/MR, иначе compare-ссылка).
- Адаптер Codex CLI, профиль `simple_fix` с обязательным `verify`.
- Telegram-уведомления, артефакты задачи.
- Пилот на самом EasyPyPilot: маленькая реальная правка.

**DoD:** карточка в «К выполнению» → ветка, изменения, зелёные проверки, отчёт и ссылка в YouGile и Telegram; перезапуск сервиса не теряет задачу; агент не трогает запущенную копию.

### M2. Ревью и цикл исправлений (2 вечера)
- Шаг `review` независимой моделью, рубрика, findings.
- Цикл `fix` с лимитом попыток, профиль `feature`.
- Итоговый отчёт по шаблону, перевод в «На проверке», обработка «Доработки».

**DoD:** на 3 реальных задачах ревью нашло хотя бы одну реальную проблему; ни одна задача не попала в «На проверке» без зелёных проверок.

### M3. Диалог (1–2 вечера)
- Вопросы агента → `questions` → комментарий YouGile + Telegram.
- Ответ → resume сессии (или повторный промпт с артефактами) → продолжение.
- Колонка «На уточнении», переключение на другую задачу во время ожидания.

**DoD:** ответ из любого канала возобновляет задачу без потери контекста.

### M4. Мультирепозиторий (2 вечера)
- `projects` в БД, карта репозиториев, worktree на каждый проект, одинаковые ветки, сводный отчёт со всеми MR.
- `memory/<project>` — начальная память.

**DoD:** задача по двум репозиториям проходит полный цикл.

### M5. Роутер и агенты (2 вечера)
- Адаптеры OpenCode и Qwen, реестр моделей (`opencode models`), политика маршрутизации в БД, fallback при лимитах, учёт usage в бюджет.

**DoD:** при недоступности Codex задача продолжается другим агентом.

### M6. Память и статистика (2 вечера)
- Накопление знаний по проектам с подтверждением человеком, статистика «модель × тип задачи», корректировка роутера.

**DoD:** повторная задача по тому же проекту требует меньше анализа.

### M7. Эксплуатация (по ходу)
- systemd-юнит, автозапуск, бэкапы (SQLite API) по таймеру, Docker-изоляция, мониторинг, опциональная веб-панель с локализацией.

**DoD:** неделя работы без ручного вмешательства.

---

## 19. Тестирование

- Unit: домен (состояния, политики, бюджет, парсер шаблона, i18n).
- Integration: шаги конвейера с фейковыми портами; БД на временной SQLite.
- Contract: записанные HTTP-ответы YouGile/GitHub/GitLab; проверка mapper'ов.
- E2E: фейковый CLI-агент (скрипт), полный цикл на демо-репо.
- Smoke: `doctor` + запуск на самом EasyPyPilot.
- Цель: 100% покрытие переходов состояний и критичных guard'ов; остальное по смыслу.

## 20. Эксплуатация

- systemd unit `easypypilot` (User=ivg) или user unit + linger.
- Логи в journald + файл; метрики на localhost; бэкап БД ночью на HDD.
- Обновление: `git pull`, `uv sync`, `alembic upgrade head`, рестарт.
- Retention: логи 14 дней, артефакты 30 дней, метрики бессрочно.
- Ресурсы: старт с 2 параллельных задач; пересмотреть после измерений на 32 ГБ ОЗУ.

## 21. Риски

| Риск | Мера |
|---|---|
| Агент ломает код самого EasyPyPilot | работа только в worktree, обязательные тесты, нет auto-merge, приёмка человеком |
| Правдоподобный, но неверный код | verify + независимое ревью + приёмка |
| Лимиты Codex/OpenRouter | fallback-адаптеры, бюджет, очередь |
| Утечка секретов/корпоративного кода | env-секреты, redaction, `allowed_providers` |
| Prompt injection из карточек | недоверенный ввод, ограниченные права, ревью |
| Обрыв VPN | pause + восстановление, outbox |
| Выгорание владельца | один день в неделю без программирования, лимит вечерних часов |

## 22. Приложение A: пример карточки YouGile

```markdown
## Контекст
Сервис тарифов списывает деньги с виртуального счёта клиента. При недостатке
средств списание отклоняется, а клиент узнаёт об этом только в личном кабинете
(тикеты поддержки #4512, #4601). В auth-bot уже есть отправка сообщений
(auth-bot/notifications.py), tariff-service публикует событие balance_changed.
Нужно связать их, чтобы клиент успевал пополнить счёт. Попытка #389 откатана
из-за дублей уведомлений. Документация: tariff-service/docs/billing.md.

## Требования
- При достижении порога уведомлять владельца виртуального счёта.
- Уведомление отправляет бот авторизации.
- Не дублировать уведомление в течение суток.
- Порог задаётся конфигом, по умолчанию 100 рублей.

## Критерии приёмки
- [ ] При балансе <= порога создаётся событие в сервисе тарифов
- [ ] Бот отправляет сообщение владельцу счёта
- [ ] Нет повторного уведомления в течение 24 часов
- [ ] Unit-тесты на событие и отправку, интеграционный тест с моком бота

## Проект
tariff-service, auth-bot

## Дополнительно
- тип: feature
- ветка от: develop
- бюджет: 5
- не трогать: миграции БД
```

## 23. Приложение B: пример настроек в БД

```yaml
server:      { max_parallel_tasks: 2, workdir: /home/ivg/easypypilot }
autonomy:    { mode: balanced, max_fix_attempts: 3, max_task_minutes: 120 }
budget:      { mode: global, monthly_limit_usd: 100, per_task_default_usd: 3 }
permissions: { create_branch: true, push_branch: true, create_merge_request: true,
               merge: false, deploy: false, access_production: false }
ui:          { language: ru, timezone: Europe/Moscow }
yougile:     { polling_interval_seconds: 30 }
observability: { log_level: info, metrics_enabled: true, metrics_port: 9101,
                 retention_days: { logs: 14, artifacts: 30 } }
```
