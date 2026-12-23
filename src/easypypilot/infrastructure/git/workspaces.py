"""Git worktree based isolation for tasks."""

from __future__ import annotations

import os
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

_LOCKS: dict[Path, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


def _repo_lock(path: Path) -> threading.Lock:
    """One lock per origin repository: git worktree operations must not race."""
    resolved = path.resolve()
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(resolved, threading.Lock())


class GitError(RuntimeError):
    """A git command failed."""


@dataclass(frozen=True)
class Workspace:
    """An isolated checkout of one project for one task."""

    path: Path
    branch: str
    project: str
    origin: Path


class WorkspaceManager:
    """Creates and cleans git worktrees under a runtime directory."""

    def __init__(self, root: Path) -> None:
        self._root = root

    @property
    def root(self) -> Path:
        return self._root

    def prepare(
        self,
        *,
        project_name: str,
        project_path: Path,
        task_key: str,
        branch: str,
        base_branch: str,
        detach: bool = False,
    ) -> Workspace:
        target = self._root / task_key / project_name
        if target.exists():
            return Workspace(target, branch, project_name, project_path)

        target.parent.mkdir(parents=True, exist_ok=True)
        with _repo_lock(project_path):
            if detach:
                self._git(
                    project_path, "worktree", "add", "--detach", str(target), base_branch
                )
            elif self._branch_exists(project_path, branch):
                self._git(project_path, "worktree", "add", str(target), branch)
            else:
                self._git(
                    project_path, "worktree", "add", "-b", branch, str(target), base_branch
                )
        return Workspace(target, branch, project_name, project_path)

    def remove(self, workspace: Workspace) -> None:
        with _repo_lock(workspace.origin):
            self._git(
                workspace.origin, "worktree", "remove", "--force", str(workspace.path)
            )

    def commit_all(self, workspace: Workspace, message: str) -> bool:
        """Stage and commit everything; returns False when there is nothing to commit."""
        self._git(workspace.path, "add", "-A")
        status = self._git(workspace.path, "status", "--porcelain")
        if not status.strip():
            return False
        self._git(workspace.path, "commit", "-m", message)
        return True

    def push(
        self,
        workspace: Workspace,
        remote: str = "origin",
        *,
        token: str | None = None,
        username: str = "x-access-token",
    ) -> None:
        """Push the branch; a token is passed via env, never via argv."""
        args, env = self._push_command(workspace, remote, token, username)
        self._git(workspace.path, *args, env=env)

    @staticmethod
    def _push_command(
        workspace: Workspace,
        remote: str,
        token: str | None,
        username: str,
    ) -> tuple[list[str], dict[str, str] | None]:
        args: list[str] = []
        env: dict[str, str] | None = None
        if token:
            helper = (
                f"!f() {{ echo username={username}; "
                'echo "password=${EASYPYPILOT_GIT_TOKEN}"; }; f'
            )
            args.extend(
                ["-c", "credential.helper=", "-c", f"credential.helper={helper}"]
            )
            env = {**os.environ, "EASYPYPILOT_GIT_TOKEN": token}
        args.extend(["push", "-u", remote, workspace.branch])
        return args, env

    def head_sha(self, workspace: Workspace) -> str:
        return self._git(workspace.path, "rev-parse", "HEAD").strip()

    @staticmethod
    def current_branch(repo: Path) -> str:
        result = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=repo,
            capture_output=True,
            text=True,
        )
        return result.stdout.strip() if result.returncode == 0 else ""

    def diff_stat(self, workspace: Workspace, base: str) -> str:
        return self._git(workspace.path, "diff", "--stat", base)

    def diff(self, workspace: Workspace, base: str) -> str:
        """Diff against base including uncommitted and untracked changes."""
        # Intent-to-add makes untracked files visible in `git diff`
        # without staging their content.
        self._git(workspace.path, "add", "-N", ".")
        return self._git(workspace.path, "diff", base)

    def _branch_exists(self, repo: Path, branch: str) -> bool:
        result = subprocess.run(
            ["git", "rev-parse", "--verify", "--quiet", branch],
            cwd=repo,
            capture_output=True,
            text=True,
        )
        return result.returncode == 0

    @staticmethod
    def _git(cwd: Path, *args: str, env: dict[str, str] | None = None) -> str:
        result = subprocess.run(
            ["git", *args], cwd=cwd, capture_output=True, text=True, env=env
        )
        if result.returncode != 0:
            raise GitError(
                f"git {' '.join(args)} (в {cwd}): {result.stderr.strip() or result.stdout.strip()}"
            )
        return result.stdout
