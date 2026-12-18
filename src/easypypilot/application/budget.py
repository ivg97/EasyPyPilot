"""Budget limits over monthly usage."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from easypypilot.application.ports import UsageReader
from easypypilot.config.service import SettingsService


@dataclass(frozen=True)
class BudgetSnapshot:
    mode: str
    spent_total: float
    limit_total: float | None
    spent_by_provider: dict[str, float] = field(default_factory=dict)
    limits_by_provider: dict[str, float] = field(default_factory=dict)

    @property
    def remaining_total(self) -> float | None:
        if self.limit_total is None:
            return None
        return max(self.limit_total - self.spent_total, 0.0)

    def remaining_for(self, provider: str) -> float | None:
        limit = self.limits_by_provider.get(provider)
        if limit is None:
            return None
        return max(limit - self.spent_by_provider.get(provider, 0.0), 0.0)

    def allows(self, provider: str, estimated_usd: float = 0.0) -> bool:
        if (
            self.mode in {"global", "hybrid"}
            and self.limit_total is not None
            and self.spent_total + estimated_usd > self.limit_total
        ):
            return False
        if self.mode in {"per_provider", "hybrid"}:
            limit = self.limits_by_provider.get(provider)
            if (
                limit is not None
                and self.spent_by_provider.get(provider, 0.0) + estimated_usd > limit
            ):
                return False
        return True

    @property
    def exhausted(self) -> bool:
        if (
            self.mode in {"global", "hybrid"}
            and self.limit_total is not None
            and self.spent_total >= self.limit_total
        ):
            return True
        if self.mode == "per_provider":
            if not self.limits_by_provider:
                return False
            return all(
                self.spent_by_provider.get(provider, 0.0) >= limit
                for provider, limit in self.limits_by_provider.items()
            )
        return False


class BudgetService:
    def __init__(self, settings: SettingsService, usage: UsageReader) -> None:
        self._settings = settings
        self._usage = usage

    def snapshot(self, now: datetime | None = None) -> BudgetSnapshot:
        mode = str(self._settings.get("budget.mode"))
        spent = self._usage.month_totals(now)
        spent_total = sum(spent.values())

        limit_total: float | None
        if mode == "global":
            limit_total = float(self._settings.get("budget.monthly_limit_usd"))
            limits: dict[str, float] = {}
        else:
            raw = self._settings.get("budget.per_provider")
            limits = (
                {str(key): float(value) for key, value in raw.items()}
                if isinstance(raw, dict)
                else {}
            )
            limit_total = (
                float(self._settings.get("budget.monthly_limit_usd"))
                if mode == "hybrid"
                else None
            )

        return BudgetSnapshot(
            mode=mode,
            spent_total=spent_total,
            limit_total=limit_total,
            spent_by_provider=spent,
            limits_by_provider=limits,
        )

    def can_start_task(self, now: datetime | None = None) -> bool:
        return not self.snapshot(now).exhausted
