"""Local FastAPI app: /healthz and /metrics."""

from __future__ import annotations

from dataclasses import asdict

from fastapi import FastAPI, Response
from fastapi.responses import HTMLResponse
from prometheus_client import CONTENT_TYPE_LATEST

from easypypilot.infrastructure.i18n.translator import Translator
from easypypilot.infrastructure.observability.health import HealthChecker
from easypypilot.infrastructure.observability.metrics import render_metrics
from easypypilot.interfaces.http.dashboard import DashboardService, render_dashboard


def create_app(checker: HealthChecker, dashboard: DashboardService | None = None) -> FastAPI:
    app = FastAPI(
        title="EasyPyPilot",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.get("/healthz")
    def healthz(response: Response) -> dict[str, object]:
        results = checker.run()
        healthy = all(item.ok for item in results if item.required)
        response.status_code = 200 if healthy else 503
        return {
            "status": "ok" if healthy else "fail",
            "checks": [asdict(item) for item in results],
        }

    @app.get("/metrics")
    def metrics() -> Response:
        return Response(content=render_metrics(), media_type=CONTENT_TYPE_LATEST)

    @app.get("/", response_class=HTMLResponse)
    def index(lang: str | None = None) -> HTMLResponse:
        if dashboard is None:
            return HTMLResponse("<h1>EasyPyPilot</h1>")
        data = dashboard.snapshot()
        translator = Translator(lang or data.language)
        return HTMLResponse(render_dashboard(data, translator))

    return app
