from __future__ import annotations

from easypypilot.infrastructure.observability.metrics import (
    observe_task_states,
    render_metrics,
)


def test_render_contains_domain_metrics() -> None:
    observe_task_states({"queued": 2, "implementing": 1})

    payload = render_metrics().decode("utf-8")

    assert "easypypilot_tasks_total" in payload
    assert 'state="queued"' in payload
    assert 'state="implementing"' in payload
    assert "easypypilot_budget_remaining_usd" in payload
