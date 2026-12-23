from __future__ import annotations

import subprocess
import threading
from pathlib import Path

import pytest

from easypypilot.infrastructure.git.workspaces import Workspace, WorkspaceManager


def git(cwd: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True)
    return result.stdout


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    path = tmp_path / "project"
    path.mkdir()
    git(path, "init", "-b", "main")
    git(path, "config", "user.email", "test@example.com")
    git(path, "config", "user.name", "Test")
    (path / "app.py").write_text("print('hello')\n", encoding="utf-8")
    git(path, "add", "-A")
    git(path, "commit", "-m", "init")
    git(path, "branch", "develop")
    return path


def test_prepare_creates_worktree_and_branch(repo: Path, tmp_path: Path) -> None:
    manager = WorkspaceManager(tmp_path / "workspaces")

    workspace = manager.prepare(
        project_name="demo",
        project_path=repo,
        task_key="EPP-1",
        branch="feature/EPP-1-demo",
        base_branch="develop",
    )

    assert workspace.path.exists()
    assert (workspace.path / "app.py").exists()
    current = git(workspace.path, "rev-parse", "--abbrev-ref", "HEAD").strip()
    assert current == "feature/EPP-1-demo"


def test_prepare_is_idempotent(repo: Path, tmp_path: Path) -> None:
    manager = WorkspaceManager(tmp_path / "workspaces")
    kwargs = dict(
        project_name="demo",
        project_path=repo,
        task_key="EPP-1",
        branch="feature/EPP-1-demo",
        base_branch="develop",
    )
    first = manager.prepare(**kwargs)
    second = manager.prepare(**kwargs)
    assert first.path == second.path


def test_commit_and_remove(repo: Path, tmp_path: Path) -> None:
    manager = WorkspaceManager(tmp_path / "workspaces")
    workspace = manager.prepare(
        project_name="demo",
        project_path=repo,
        task_key="EPP-2",
        branch="feature/EPP-2-demo",
        base_branch="develop",
    )
    (workspace.path / "new.py").write_text("x = 1\n", encoding="utf-8")

    assert manager.commit_all(workspace, "EPP-2: add new.py") is True
    assert manager.commit_all(workspace, "EPP-2: nothing") is False
    log = git(workspace.path, "log", "--oneline", "-1")
    assert "EPP-2" in log
    sha = manager.head_sha(workspace)
    assert len(sha) == 40

    manager.remove(workspace)
    assert not workspace.path.exists()
    branches = git(repo, "branch", "--list", "feature/EPP-2-demo")
    assert "feature/EPP-2-demo" in branches


def test_parallel_prepare_on_same_repo(repo: Path, tmp_path: Path) -> None:
    manager = WorkspaceManager(tmp_path / "workspaces")
    results = []
    errors: list[Exception] = []

    def prepare(task_key: str) -> None:
        try:
            results.append(
                manager.prepare(
                    project_name="demo",
                    project_path=repo,
                    task_key=task_key,
                    branch=f"feature/{task_key}",
                    base_branch="develop",
                )
            )
        except Exception as exc:  # noqa: BLE001 - collected for the assertion
            errors.append(exc)

    threads = [
        threading.Thread(target=prepare, args=(f"EPP-{index}",)) for index in (10, 11)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert len({item.path for item in results}) == 2


def test_detached_worktree_for_branch_checked_out_elsewhere(repo: Path, tmp_path: Path) -> None:
    git(repo, "checkout", "-b", "shared")
    manager = WorkspaceManager(tmp_path / "workspaces")

    workspace = manager.prepare(
        project_name="demo",
        project_path=repo,
        task_key="EPP-20",
        branch="shared",
        base_branch="shared",
        detach=True,
    )

    head = git(workspace.path, "rev-parse", "--abbrev-ref", "HEAD").strip()
    assert head == "HEAD"  # detached, the main checkout keeps "shared"
    main_head = git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip()
    assert main_head == "shared"


def test_push_command_hides_token(tmp_path: Path) -> None:
    manager = WorkspaceManager(tmp_path / "workspaces")
    workspace = Workspace(tmp_path, "feature/x", "demo", tmp_path)

    args, env = manager._push_command(workspace, "origin", "secret-token", "x-access-token")

    assert "secret-token" not in " ".join(args)
    assert any("credential.helper=" in arg for arg in args)
    assert env is not None
    assert env["EASYPYPILOT_GIT_TOKEN"] == "secret-token"


def test_push_to_bare_remote(repo: Path, tmp_path: Path) -> None:
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True)
    git(repo, "remote", "add", "origin", str(bare))
    manager = WorkspaceManager(tmp_path / "workspaces")
    workspace = manager.prepare(
        project_name="demo",
        project_path=repo,
        task_key="EPP-30",
        branch="feature/EPP-30-x",
        base_branch="develop",
    )
    (workspace.path / "pushed.py").write_text("x = 1\n", encoding="utf-8")
    manager.commit_all(workspace, "EPP-30: push test")

    manager.push(workspace)

    branches = subprocess.run(
        ["git", "--git-dir", str(bare), "branch"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "feature/EPP-30-x" in branches
