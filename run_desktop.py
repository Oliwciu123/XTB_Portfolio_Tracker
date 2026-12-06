"""Entry point for the portable Windows desktop build (PyInstaller)."""

from __future__ import annotations

from stock_portfolio_tracker.desktop import main
from stock_portfolio_tracker.paths import ensure_app_cwd

if __name__ == "__main__":
    ensure_app_cwd()
    raise SystemExit(main())
