from __future__ import annotations

from easypypilot.infrastructure.git.branch_strategy import plan_branch, slugify, task_ref


def test_slugify_transliterates_russian() -> None:
    assert slugify("Добавить кеширование RAG-запросов") == "dobavit-keshirovanie-rag-zaprosov"


def test_slugify_limits_length() -> None:
    assert len(slugify("a" * 100, max_length=10)) == 10


def test_slugify_fallback() -> None:
    assert slugify("!!!") == "task"


def test_task_ref() -> None:
    assert task_ref("123") == "EPP-123"
    assert task_ref("EPP-7") == "EPP-7"
    assert task_ref("DEL-1") == "DEL-1"


def test_gitflow_feature_uses_develop() -> None:
    plan = plan_branch(
        external_id="12",
        title="Добавить уведомление",
        task_type="feature",
        strategy="gitflow",
        default_branch="main",
        develop_branch="develop",
    )
    assert plan.name == "feature/EPP-12-dobavit-uvedomlenie"
    assert plan.base == "develop"
    assert plan.target == "develop"


def test_gitflow_hotfix_uses_main() -> None:
    plan = plan_branch(
        external_id="13",
        title="Срочный фикс",
        task_type="hotfix",
        strategy="gitflow",
        default_branch="main",
        develop_branch="develop",
    )
    assert plan.name.startswith("hotfix/EPP-13-")
    assert plan.base == "main"
    assert plan.target == "main"


def test_trunk_strategy() -> None:
    plan = plan_branch(
        external_id="14",
        title="Fix",
        task_type="bugfix",
        strategy="trunk",
        default_branch="main",
    )
    assert plan.base == "main"
    assert plan.target == "main"
