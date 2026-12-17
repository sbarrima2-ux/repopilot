"""Sync compiled frontend/dist assets into backend/repopilot/_static for wheel/sdist packaging."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_DIST = ROOT / "frontend" / "dist"
DST_STATIC = ROOT / "backend" / "repopilot" / "_static"


def main() -> int:
    if not (SRC_DIST / "index.html").is_file():
        print(
            f"Error: Compiled frontend not found at {SRC_DIST}. Run 'npm --prefix frontend run build' first.",
            file=sys.stderr,
        )
        return 1

    if DST_STATIC.exists():
        shutil.rmtree(DST_STATIC)
    shutil.copytree(SRC_DIST, DST_STATIC)
    count = sum(1 for p in DST_STATIC.rglob("*") if p.is_file())
    print(f"Synced {count} frontend asset(s) from {SRC_DIST} -> {DST_STATIC}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
