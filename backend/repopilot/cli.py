"""Command-line interface for RepoPilot (`repopilot serve` and `repopilot analyze`)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from repopilot import __version__
from repopilot.analyzer.pipeline import RepoPilotService
from repopilot.config import Settings
from repopilot.models import AnalyzeRequest
from repopilot.security import SecurityValidationError, redact_secrets


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="repopilot",
        description="RepoPilot — Understand any codebase with deterministic architecture maps, Codebase GPS, Contribution Radar, and Change Impact.",
    )
    parser.add_argument("--version", action="version", version=f"repopilot {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    serve_cmd = sub.add_parser("serve", help="Run the local RepoPilot API & web workspace server.")
    serve_cmd.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    serve_cmd.add_argument("--port", type=int, default=8420, help="Bind port (default: 8420)")
    serve_cmd.add_argument("--reload", action="store_true", help="Enable auto-reload for development")

    analyze_cmd = sub.add_parser(
        "analyze",
        help="Analyze a local repository path or public GitHub URL and export a report.",
    )
    analyze_cmd.add_argument("target", help="Local directory path or https://github.com/<owner>/<repo> URL")
    analyze_cmd.add_argument("--branch", default=None, help="Optional branch name for GitHub repositories")
    analyze_cmd.add_argument(
        "--format",
        choices=["markdown", "json", "mermaid"],
        default="markdown",
        help="Output report format (default: markdown)",
    )
    analyze_cmd.add_argument("--output", "-o", default=None, help="Write report to file path instead of stdout")
    analyze_cmd.add_argument("--force-refresh", action="store_true", help="Bypass SQLite cache and re-analyze")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "serve":
        import uvicorn

        if args.host not in ("127.0.0.1", "localhost", "::1"):
            print(
                f"Warning: Binding RepoPilot to non-loopback address '{args.host}'. "
                "RepoPilot is designed for single-user local execution; set REPOPILOT_ALLOWED_ROOTS "
                "and REPOPILOT_ALLOWED_HOSTS and place it behind an authenticated reverse proxy if exposed.",
                file=sys.stderr,
            )
        uvicorn.run(
            "repopilot.api.app:app",
            host=args.host,
            port=args.port,
            reload=args.reload,
        )
        return 0

    if args.command == "analyze":
        target = args.target.strip()
        source_type = "github" if target.startswith(("http://", "https://")) else "local"
        service = RepoPilotService(Settings.from_env())
        try:
            summary = service.analyze_repo(
                AnalyzeRequest(
                    source_type=source_type,
                    source=target,
                    branch=args.branch,
                    force_refresh=args.force_refresh,
                )
            )
            report_text, _, _ = service.export_report(summary.repo_id, args.format)
        except (SecurityValidationError, Exception) as exc:
            print(f"Error: {redact_secrets(str(exc))}", file=sys.stderr)
            return 1

        if args.output:
            out_path = Path(args.output).expanduser()
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(report_text, encoding="utf-8")
            print(f"Wrote {args.format} report for {summary.name} to {out_path}")
        else:
            print(report_text)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
