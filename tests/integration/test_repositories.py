from __future__ import annotations

from pathlib import Path

from easypypilot.domain.states import TaskState
from easypypilot.domain.task import Task
from easypypilot.infrastructure.storage.repositories.projects import Project, ProjectRepository
from easypypilot.infrastructure.storage.repositories.tasks import TaskRepository


def make_task(task_id: str, yougile_id: str) -> Task:
    return Task(id=task_id, key=f"EPP-{yougile_id}", title="T", yougile_id=yougile_id)


def test_save_and_load(database) -> None:
    repo = TaskRepository(database.session_factory)
    task = make_task("1", "42")
    task.transition_to(TaskState.TRIAGED)
    repo.save(task)

    loaded = repo.get("1")
    assert loaded is not None
    assert loaded.status is TaskState.TRIAGED
    assert loaded.key == "EPP-42"
    assert repo.get_by_yougile("42").key == "EPP-42"  # type: ignore[union-attr]


def test_update_existing(database) -> None:
    repo = TaskRepository(database.session_factory)
    task = make_task("1", "42")
    repo.save(task)
    task.transition_to(TaskState.TRIAGED)
    repo.save(task)

    loaded = repo.get("1")
    assert loaded is not None
    assert loaded.status is TaskState.TRIAGED


def test_list_unfinished_excludes_human_states(database) -> None:
    repo = TaskRepository(database.session_factory)

    active = make_task("1", "1")
    active.transition_to(TaskState.TRIAGED)
    implementing = make_task("2", "2")
    implementing.transition_to(TaskState.TRIAGED)
    implementing.transition_to(TaskState.IMPLEMENTING)
    ready = make_task("3", "3")
    for state in (
        TaskState.TRIAGED,
        TaskState.QUEUED,
        TaskState.IMPLEMENTING,
        TaskState.VERIFYING,
        TaskState.READY_FOR_REVIEW,
    ):
        ready.transition_to(state)
    accepted = make_task("4", "4")
    for state in (
        TaskState.TRIAGED,
        TaskState.QUEUED,
        TaskState.IMPLEMENTING,
        TaskState.VERIFYING,
        TaskState.READY_FOR_REVIEW,
        TaskState.ACCEPTED,
    ):
        accepted.transition_to(state)

    for task in (active, implementing, ready, accepted):
        repo.save(task)

    unfinished = {task.id for task in repo.list_unfinished()}
    assert unfinished == {"1", "2"}


def test_project_upsert_and_list(database, tmp_path: Path) -> None:
    repo = ProjectRepository(database.session_factory)
    project = Project(
        name="demo",
        path=tmp_path / "demo",
        forge="gitlab",
        remote_url="git@gitlab.com:group/demo.git",
        checks={"test": "pytest"},
    )
    repo.upsert(project)

    loaded = repo.get("demo")
    assert loaded is not None
    assert loaded.forge == "gitlab"
    assert loaded.checks == {"test": "pytest"}
    assert [item.name for item in repo.list()] == ["demo"]
