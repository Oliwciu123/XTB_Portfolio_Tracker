"""Desktop app builds the same report from a history zip. No private exports."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from stock_portfolio_tracker.parser import discover_export_files
from stock_portfolio_tracker.session import report_from_zip_bytes

FIXTURES = Path(__file__).parent / "fixtures"


def _history_zip(tmp_path: Path) -> Path:
    usd = FIXTURES / "xtb_currency_prefix_cash_ops.csv"
    eur = (
        usd.read_text(encoding="utf-8")
        .replace("11111111", "22222222")
        .replace("PLN to USD", "PLN to EUR")
    )
    pln = (
        usd.read_text(encoding="utf-8")
        .replace("11111111", "33333333")
        .replace("PLN to USD", "EUR to PLN")
        .replace("EX.US", "PKO.PL")
    )
    archive = tmp_path / "history.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.write(usd, "11111111/USD_11111111_2006-01-01_2026-10-08.csv")
        zf.writestr("22222222/EUR_22222222_2006-01-01_2026-08-01.csv", eur)
        zf.writestr("33333333/PLN_33333333_2006-01-01_2026-10-08.csv", pln)
    return archive


def test_zip_bytes_run_existing_report_pipeline(tmp_path: Path, monkeypatch):
    seen: dict[str, object] = {}

    def fake_generate_report(
        data_dir,
        output_dir,
        currency="pln",
        use_cache=True,
        refresh_latest=True,
        on_progress=None,
        language="en",
        theme="light",
    ):
        files = discover_export_files(data_dir)
        seen["files"] = sorted(path.name for path in files)
        seen["currencies"] = sorted(path.name.split("_", 1)[0] for path in files)
        seen["currency"] = currency
        seen["language"] = language
        seen["theme"] = theme
        seen["refresh_latest"] = refresh_latest
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        report = output_dir / "report.html"
        report.write_text(
            "<html><h1>Stock Portfolio Tracker</h1><h2>Overview</h2></html>", encoding="utf-8"
        )
        return report

    monkeypatch.setattr("stock_portfolio_tracker.session.generate_report", fake_generate_report)
    archive = _history_zip(tmp_path)
    report = report_from_zip_bytes(
        archive.read_bytes(),
        tmp_path / "work",
        currency="pln",
        refresh_latest=False,
    )
    assert "Stock Portfolio Tracker" in report.read_text(encoding="utf-8")
    assert seen["currencies"] == ["EUR", "PLN", "USD"]
    assert seen["currency"] == "pln"
    assert seen["refresh_latest"] is False


def test_windows_drop_fills_a_zip_path():
    from stock_portfolio_tracker.desktop import parse_dropped_paths

    assert parse_dropped_paths("{C:/Users/me/history.zip}") == ["C:/Users/me/history.zip"]
    assert parse_dropped_paths("{C:\\Users\\me\\a.zip} {C:\\Users\\me\\notes.txt}") == [
        "C:\\Users\\me\\a.zip"
    ]


def test_window_has_progress_and_no_offline_switch(tmp_path: Path, monkeypatch):
    pytest.importorskip("tkinter")
    import tkinter as tk

    from stock_portfolio_tracker.desktop import AnalyzerApp

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    root.withdraw()
    app = AnalyzerApp(root)
    texts: list[str] = []

    def walk(widget) -> None:
        try:
            texts.append(str(widget.cget("text")))
        except tk.TclError:
            pass
        for child in widget.winfo_children():
            walk(child)

    walk(app.root)
    blob = " ".join(texts)
    assert "USD/EUR" not in blob
    assert "XTB PORTFOLIO ANALYZER" not in blob
    assert "Stock Portfolio Tracker" in blob
    assert "Import your account history as a ZIP file to generate a report." not in blob
    assert "Drop your history ZIP here" in blob

    from stock_portfolio_tracker.desktop import _DESKTOP_START_HTML

    assert "Import your account history as a ZIP file" not in _DESKTOP_START_HTML
    assert "or click to select an XTB export archive" not in _DESKTOP_START_HTML
    assert "bg-marquee-layer" in _DESKTOP_START_HTML
    assert "Drop your history ZIP here" in _DESKTOP_START_HTML
    assert app.progress is not None
    monkeypatch.setattr(app, "_start", lambda path: None)
    app._choose(str(tmp_path / "history.zip"))
    assert app.zip_path.get().endswith("history.zip")
    assert app._drop_label.cget("text") == "history.zip"
    root.destroy()


def test_window_load_zip_without_opening_report(tmp_path: Path, monkeypatch):
    pytest.importorskip("tkinter")
    import tkinter as tk

    from stock_portfolio_tracker.desktop import AnalyzerApp

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    root.withdraw()

    def fake_generate_report(
        data_dir,
        output_dir,
        currency="pln",
        use_cache=True,
        refresh_latest=True,
        on_progress=None,
        language="en",
        theme="light",
    ):
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        report = output_dir / "report.html"
        report.write_text("<html><h2>Overview</h2></html>", encoding="utf-8")
        return report

    monkeypatch.setattr("stock_portfolio_tracker.session.generate_report", fake_generate_report)
    app = AnalyzerApp(root)
    report = app.load_zip(
        _history_zip(tmp_path),
        currency="eur",
        refresh_latest=False,
        present=False,
        upload_root=tmp_path / "uploads",
    )
    assert report.is_file()
    assert app.report_path == report
    root.destroy()


def test_ui_prefs_recent_zip_and_start_screen_rendering(tmp_path: Path, monkeypatch):
    from stock_portfolio_tracker import i18n
    from stock_portfolio_tracker.desktop import _DESKTOP_START_HTML, render_start_screen_html

    monkeypatch.setattr(i18n, "app_writable_root", lambda: tmp_path)

    # Defaults are EN + light + no recent ZIP
    prefs = i18n.load_ui_prefs()
    assert prefs["language"] == "en"
    assert prefs["theme"] == "light"
    assert i18n.get_valid_last_zip() is None

    # Persist Polish + Dark Mode + last ZIP file
    sample_zip = tmp_path / "my_xtb_export.zip"
    sample_zip.write_bytes(b"PK\x05\x06" + b"\x00" * 18)
    i18n.save_ui_prefs(language="pl", theme="dark")
    i18n.record_last_zip(sample_zip, "my_xtb_export.zip")

    recent = i18n.get_valid_last_zip()
    assert recent is not None
    assert recent["name"] == "my_xtb_export.zip"
    assert Path(recent["path"]).resolve() == sample_zip.resolve()

    rendered = render_start_screen_html()
    assert 'lang="pl"' in rendered
    assert 'data-theme="dark"' in rendered
    assert "my_xtb_export.zip" in rendered
    # Ensure Start Screen uses location.replace so Mouse Back never jumps back to ZIP upload
    assert "window.location.replace(st.report_url)" in _DESKTOP_START_HTML
    assert "filter: blur(" not in _DESKTOP_START_HTML
    assert "backdrop-filter:" not in _DESKTOP_START_HTML

    # Clearing removes recent ZIP cleanly
    i18n.clear_last_zip()
    assert i18n.get_valid_last_zip() is None


def test_frameless_desktop_chrome_and_window_controls():
    from stock_portfolio_tracker.desktop import _DESKTOP_START_HTML, _LiveReportBridge

    # Custom integrated frameless titlebar is present in Start Screen HTML
    assert "win-chrome-bar" in _DESKTOP_START_HTML
    assert "pywebview-drag-region" in _DESKTOP_START_HTML
    assert "window_minimize" in _DESKTOP_START_HTML
    assert "window_toggle_maximize" in _DESKTOP_START_HTML
    assert "window_close" in _DESKTOP_START_HTML

    class DummyWindow:
        def __init__(self) -> None:
            self.calls: list[str] = []

        def minimize(self) -> None:
            self.calls.append("minimize")

        def maximize(self) -> None:
            self.calls.append("maximize")

        def restore(self) -> None:
            self.calls.append("restore")

        def destroy(self) -> None:
            self.calls.append("destroy")

    bridge = _LiveReportBridge(html_path=Path("."), currency="pln")
    win = DummyWindow()
    bridge.set_window(win)

    assert bridge.window_minimize() == {"ok": True}
    assert bridge.window_toggle_maximize() == {"ok": True, "maximized": True}
    assert bridge.window_toggle_maximize() == {"ok": True, "maximized": False}
    assert bridge.window_close() == {"ok": True}
    assert win.calls == ["minimize", "maximize", "restore", "destroy"]


def test_polish_metric_definitions_and_indicator_guides_are_fully_localized():
    from stock_portfolio_tracker.definitions import (
        METRIC_DEFINITIONS,
        METRIC_DEFINITIONS_PL,
        definitions_json_map,
    )

    # Every defined metric key must have a complete Polish translation
    assert set(METRIC_DEFINITIONS.keys()) == set(METRIC_DEFINITIONS_PL.keys())
    pl_map = definitions_json_map("pl")
    en_map = definitions_json_map("en")
    assert pl_map["nav"]["title"] == "Wartość aktywów netto portfela (NAV)"
    assert "Gotówka powiększona" in str(pl_map["nav"]["summary"])
    assert "Sharpe" in str(pl_map["sharpe"]["title"])
    assert pl_map["pit38_total_tax"]["title"] == "Łączny podatek PIT-38 do zapłaty"
    assert en_map["nav"]["title"] == "Portfolio Net Asset Value (NAV)"
    for key in METRIC_DEFINITIONS:
        assert pl_map[key]["summary"] != en_map[key]["summary"]
        assert pl_map[key]["explanation"] != en_map[key]["explanation"]
