"""Project registry repository."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from easypypilot.infrastructure.storage.models import ProjectRow


@dataclass(frozen=True)
class Project:
    name: str
    path: Path
    forge: str = "local"
    remote_url: str | None = None
    default_branch: str = "main"
    develop_branch: str | None = None
    strategy: str = "gitflow"
    checks: dict[str, str] = field(default_factory=dict)
    allowed_providers: list[str] = field(default_factory=list)
    budget: dict[str, Any] = field(default_factory=dict)
    enabled: bool = True


class ProjectRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def get(self, name: str) -> Project | None:
        with self._session_factory() as session:
            row = session.get(ProjectRow, name)
            return None if row is None else _to_domain(row)

    def list(self) -> list[Project]:
        with self._session_factory() as session:
            rows = session.scalars(sa.select(ProjectRow).order_by(ProjectRow.name))
            return [_to_domain(row) for row in rows]

    def upsert(self, project: Project) -> None:
        with self._session_factory() as session:
            row = session.get(ProjectRow, project.name)
            if row is None:
                row = ProjectRow(name=project.name)
                session.add(row)
            row.path = str(project.path)
            row.forge = project.forge
            row.remote_url = project.remote_url
            row.default_branch = project.default_branch
            row.develop_branch = project.develop_branch
            row.strategy = project.strategy
            row.checks_json = dict(project.checks)
            row.allowed_providers_json = list(project.allowed_providers)
            row.budget_json = dict(project.budget)
            row.enabled = project.enabled
            session.commit()


def _to_domain(row: ProjectRow) -> Project:
    return Project(
        name=row.name,
        path=Path(row.path),
        forge=row.forge,
        remote_url=row.remote_url,
        default_branch=row.default_branch,
        develop_branch=row.develop_branch,
        strategy=row.strategy,
        checks=dict(row.checks_json or {}),
        allowed_providers=list(row.allowed_providers_json or []),
        budget=dict(row.budget_json or {}),
        enabled=row.enabled,
    )
