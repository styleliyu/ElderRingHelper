from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .core import (
    ApiClient,
    CrawlStore,
    CrawlerError,
    RiskStop,
    RunLimitReached,
    crawl,
    discover,
    load_config,
    status_report,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="低风险采集艾尔登法环 BWIKI 的最新纯文本内容"
    )
    parser.add_argument("--config", type=Path, default=Path("scope.json"))
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("discover", help="从白名单入口生成页面清单")
    commands.add_parser("crawl", help="采集清单中尚未完成的最新正文")
    commands.add_parser("run", help="依次执行 discover 和 crawl")
    commands.add_parser("status", help="显示本地清单、进度与占用")
    clear = commands.add_parser("clear-stop", help="显式解除风险停止锁")
    clear.add_argument("--reason", required=True, help="解除原因，写入本地状态")
    return parser


def _print(value: object) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True))


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    store = CrawlStore(args.data_dir)
    if args.command == "status":
        _print(status_report(store))
        return 0
    if args.command == "clear-stop":
        state = store.state()
        state["stopped"] = False
        state["stop_reason"] = None
        state["clear_stop_reason"] = args.reason
        store.save_state(state)
        _print(status_report(store))
        return 0

    try:
        config = load_config(args.config)
        client = ApiClient(config)
        if args.command in {"discover", "run"}:
            discover(config, store, client)
        if args.command in {"crawl", "run"}:
            crawl(config, store, client)
        store.record_run_requests(client.request_count)
        _print(status_report(store))
        return 0
    except RunLimitReached as error:
        request_count = locals().get("client").request_count if "client" in locals() else 0
        store.record_run_requests(request_count)
        print(f"正常暂停：{error}", file=sys.stderr)
        _print(status_report(store))
        return 0
    except RiskStop as error:
        request_count = locals().get("client").request_count if "client" in locals() else 0
        store.mark_risk_stop(str(error), request_count)
        print(f"风险停止：{error}", file=sys.stderr)
        return 2
    except CrawlerError as error:
        print(f"采集失败：{error}", file=sys.stderr)
        return 1
