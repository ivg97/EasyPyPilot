"""Gitflow branch planning and slug generation."""

from __future__ import annotations

import re
from dataclasses import dataclass

_TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}

_TYPE_TO_PREFIX = {
    "feature": "feature",
    "bugfix": "bugfix",
    "bug": "bugfix",
    "hotfix": "hotfix",
    "chore": "chore",
    "refactor": "refactor",
    "docs": "docs",
}


def slugify(text: str, max_length: int = 40) -> str:
    """Transliterate Russian and produce a kebab-case slug."""
    lowered = text.lower()
    latin = "".join(_TRANSLIT.get(char, char) for char in lowered)
    slug = re.sub(r"[^a-z0-9]+", "-", latin).strip("-")
    if len(slug) > max_length:
        slug = slug[:max_length].rstrip("-")
    return slug or "task"


@dataclass(frozen=True)
class BranchPlan:
    """Branch to create plus the MR/PR target."""

    name: str
    base: str
    target: str


def task_ref(external_id: str, prefix: str = "EPP") -> str:
    """``123`` -> ``EPP-123``; ``DEL-1`` and already prefixed ids are kept."""
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "-", external_id).strip("-")
    if re.fullmatch(r"[A-Za-z]+-\d+", cleaned):
        return cleaned.upper()
    if cleaned.upper().startswith(f"{prefix.upper()}-"):
        return cleaned.upper()
    return f"{prefix.upper()}-{cleaned}"


def plan_branch(
    *,
    external_id: str,
    title: str,
    task_type: str,
    strategy: str,
    default_branch: str,
    develop_branch: str | None = None,
    task_prefix: str = "EPP",
) -> BranchPlan:
    """Pick branch name/base/target according to gitflow or trunk."""
    reference = task_ref(external_id, task_prefix)
    kind = _TYPE_TO_PREFIX.get(task_type.lower(), "feature")
    name = f"{kind}/{reference}-{slugify(title)}"

    if strategy == "gitflow":
        develop = develop_branch or default_branch
        if kind == "hotfix":
            return BranchPlan(name=name, base=default_branch, target=default_branch)
        return BranchPlan(name=name, base=develop, target=develop)

    return BranchPlan(name=name, base=default_branch, target=default_branch)
