"""Serve the public demo UI and its public-only API from one local process."""

from __future__ import annotations

import argparse
from pathlib import Path

from fastapi.staticfiles import StaticFiles

from elden_rag.answering import AnswerService, FakeProvider
from elden_rag.application import AnswerRuntime, KnowledgeFacade, RetryPolicy
from elden_rag.evaluation.release_audit import audit_release
from elden_rag.interfaces.api import create_app
from elden_rag.interfaces.mcp import update_mcp_server_facade


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_CONFIG = ROOT / "config" / "rag" / "public-demo.toml"
DEMO_UI = ROOT / "demo"
LOCAL_OUTPUT_ROOT = ROOT / "artifacts" / "rag"


def create_demo_app(
    *, profile: str = "public-demo", mcp_host: str = "127.0.0.1"
):
    if profile not in {"local-full", "public-demo"}:
        raise ValueError("profile must be local-full or public-demo")
    if profile == "public-demo":
        report = audit_release(ROOT)
        if not report.ok:
            codes = ", ".join(item["code"] for item in report.violations[:3])
            raise RuntimeError(f"public demo release audit failed ({codes})")
        app = create_app(
            config_path=PUBLIC_CONFIG,
            project_root=ROOT,
            mcp_host=mcp_host,
        )
    else:
        app = create_app(
            output_root=LOCAL_OUTPUT_ROOT,
            project_root=ROOT,
            mcp_host=mcp_host,
        )
    service = app.state.search_service
    if service is None:
        scope = "public demo" if profile == "public-demo" else "local full"
        raise RuntimeError(f"{scope} search index is not ready")
    # Both test profiles use the deterministic offline provider.  Only the
    # public profile applies the remote/public evidence boundary.
    app.state.answer_runtime = AnswerRuntime(
        AnswerService(
            FakeProvider(
                provider_id=f"{profile}-fake",
                model_id=f"{profile}-answer-v1",
            ),
            search_service=service,
            remote=profile == "public-demo",
        ),
        retry_policy=RetryPolicy(max_retries=1, backoff_seconds=0.0),
    )
    app.state.knowledge_facade = KnowledgeFacade(
        service,
        answer_runtime=app.state.answer_runtime,
    )
    if app.state.mcp_server is not None:
        update_mcp_server_facade(app.state.mcp_server, app.state.knowledge_facade)
    app.state.demo_profile = profile
    app.mount("/", StaticFiles(directory=DEMO_UI, html=True), name="demo-ui")
    return app


# Importers (tests and ``uvicorn demo.server:app``) retain the audited public
# ASGI application.  ``python -m demo.server`` constructs only the explicitly
# selected command-line profile, so local-full never depends on public assets.
app = create_demo_app() if __name__ != "__main__" else None


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the Elden RAG local test page")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--profile",
        choices=("local-full", "public-demo"),
        default="local-full",
        help="data profile (default: local-full)",
    )
    args = parser.parse_args()
    import uvicorn

    selected_app = create_demo_app(profile=args.profile, mcp_host=args.host)
    uvicorn.run(selected_app, host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
