"""Local Google Antigravity CLI (``agy``) headless bridge for Stock Portfolio Tracker.

Routes AI requests through the user's local Antigravity CLI session and Antigravity
plan quota / AI credits instead of the Google AI Studio API key:
- Discovers ``agy`` on ``PATH`` or ``%LOCALAPPDATA%/agy/bin/agy.exe`` (PyInstaller-safe).
- Strips ``GEMINI_API_KEY`` / ``GOOGLE_API_KEY`` from the child environment so requests
  strictly use the signed-in Antigravity account.
- Streams UTF-8 prompts over ``stdin`` using ``--input-format stream-json`` /
  ``--output-format stream-json`` (avoids Windows command-line length limits), enforces
  ``--sandbox`` and ``--disable-slash-commands``, and optionally enforces ``--json-schema``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from stock_portfolio_tracker.paths import app_writable_root

DEFAULT_AGY_MODEL = "gemini-4-neon-xhigh"

SOFT_ANALYSIS_DUAL_MODELS: tuple[tuple[str, str], ...] = (
    ("gemini-4-neon-xhigh", "Gemini 4 Neon Extra High"),
    ("claude-opus-5-5-high", "Claude Opus 5.5 High"),
)

FALLBACK_AGY_MODELS: tuple[dict[str, str], ...] = (
    {
        "id": "gemini-4-neon-xhigh",
        "label": "Gemini 4 Neon (XHigh)",
        "badge": "Gemini · AGY",
    },
    {
        "id": "claude-opus-5-5-high",
        "label": "Claude Opus 5.5 (High)",
        "badge": "Claude · AGY",
    },
    {
        "id": "gemini-4-hydrogen-high",
        "label": "Gemini 4 Hydrogen (High)",
        "badge": "Gemini · AGY",
    },
    {
        "id": "gemini-4-hydrogen-medium",
        "label": "Gemini 4 Hydrogen (Medium)",
        "badge": "Gemini · AGY",
    },
    {
        "id": "claude-sonnet-5-5-high",
        "label": "Claude Sonnet 5.5 (High)",
        "badge": "Claude · AGY",
    },
    {
        "id": "gemini-4-carbon-high",
        "label": "Gemini 4 Carbon (High)",
        "badge": "Gemini · AGY",
    },
)

_MODELS_CACHE_TTL_SECONDS = 600.0
_models_cache: tuple[float, list[dict[str, str]]] | None = None

_URL_RE = re.compile(r"https?://[^\s<>()\"'\]]+")
_MD_LINK_RE = re.compile(r"\[([^\]]{2,120})\]\((https?://[^\s)]+)\)")


def _subprocess_kwargs() -> dict[str, Any]:
    if sys.platform == "win32":
        return {"creationflags": int(getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))}
    return {}


def find_agy_executable() -> Path | None:
    """Locate the local Antigravity CLI binary on PATH or standard install locations."""
    found = shutil.which("agy")
    if found:
        return Path(found)

    candidates: list[Path] = []
    if sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            candidates.append(Path(local_app) / "agy" / "bin" / "agy.exe")
        candidates.append(Path.home() / "AppData" / "Local" / "agy" / "bin" / "agy.exe")
    else:
        candidates.extend(
            [
                Path.home() / ".local" / "bin" / "agy",
                Path.home() / ".antigravity" / "bin" / "agy",
                Path("/opt/homebrew/bin/agy"),
                Path("/usr/local/bin/agy"),
                Path("/Applications/Antigravity.app/Contents/Resources/app/bin/agy"),
            ]
        )

    for path in candidates:
        try:
            if path.is_file():
                return path
        except OSError:
            continue
    return None


def _clean_agy_env() -> dict[str, str]:
    """Build subprocess env without AI Studio API keys so agy strictly uses Antigravity login."""
    blocked = {"google_api_key", "gemini_api_key"}
    return {k: v for k, v in os.environ.items() if k.lower() not in blocked}


def _model_badge(slug: str) -> str:
    low = slug.lower()
    if low.startswith("claude-"):
        return "Claude · AGY"
    if low.startswith("gemini-"):
        return "Gemini · AGY"
    return "Antigravity"


def _preferred_model_rank(slug: str) -> tuple[int, str]:
    preferred = (
        "gemini-4-neon-xhigh",
        "claude-opus-5-5-high",
        "gemini-4-neon-high",
        "gemini-4-hydrogen-high",
        "gemini-4-hydrogen-medium",
        "claude-sonnet-5-5-high",
        "claude-opus-5-5-medium",
        "claude-sonnet-5-5-medium",
        "gemini-4-carbon-high",
    )
    try:
        return (preferred.index(slug), slug)
    except ValueError:
        return (len(preferred), slug)


def list_agy_models(force_refresh: bool = False) -> list[dict[str, str]]:
    """Query ``agy models`` for available Antigravity model slugs (cached 10 min)."""
    global _models_cache
    now = time.time()
    if (
        not force_refresh
        and _models_cache is not None
        and (now - _models_cache[0]) < _MODELS_CACHE_TTL_SECONDS
    ):
        return list(_models_cache[1])

    exe = find_agy_executable()
    if exe is None:
        return list(FALLBACK_AGY_MODELS)

    try:
        proc = subprocess.run(
            [str(exe), "models"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            env=_clean_agy_env(),
            check=False,
            **_subprocess_kwargs(),
        )
    except Exception:
        return list(FALLBACK_AGY_MODELS)

    parsed: list[dict[str, str]] = []
    seen: set[str] = set()
    if proc.returncode == 0 and proc.stdout:
        for raw_line in proc.stdout.splitlines():
            line = raw_line.strip()
            if not line or line.lower().startswith("fetching"):
                continue
            if "\t" in line:
                slug, label = line.split("\t", 1)
            elif "  " in line:
                parts = re.split(r"\s{2,}", line, maxsplit=1)
                slug, label = parts[0], parts[1] if len(parts) > 1 else parts[0]
            else:
                continue
            slug = slug.strip()
            label = label.strip() or slug
            if not slug or " " in slug or slug in seen:
                continue
            seen.add(slug)
            parsed.append({"id": slug, "label": label, "badge": _model_badge(slug)})

    if not parsed:
        return list(FALLBACK_AGY_MODELS)

    parsed.sort(key=lambda item: _preferred_model_rank(item["id"]))
    _models_cache = (now, parsed)
    return list(parsed)


def read_agy_cli_settings() -> dict[str, Any]:
    """Read non-secret user preferences from ``~/.gemini/antigravity-cli/settings.json``."""
    path = Path.home() / ".gemini" / "antigravity-cli" / "settings.json"
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def agy_status(refresh_models: bool = False) -> dict[str, Any]:
    """Return safe availability and model list metadata for the Antigravity CLI engine."""
    exe = find_agy_executable()
    available = exe is not None
    settings = read_agy_cli_settings() if available else {}
    models = (
        list_agy_models(force_refresh=refresh_models) if available else list(FALLBACK_AGY_MODELS)
    )
    default_id = (
        DEFAULT_AGY_MODEL
        if any(m["id"] == DEFAULT_AGY_MODEL for m in models)
        else (models[0]["id"] if models else DEFAULT_AGY_MODEL)
    )
    return {
        "available": available,
        "executable": str(exe) if exe else "",
        "default_model": default_id,
        "models": models,
        "use_g1_credits": bool(settings.get("useG1Credits", False)),
    }


def _normalize_json_schema(node: Any) -> Any:
    """Convert Gemini uppercase schema types (``OBJECT``, ``STRING``) to standard JSON Schema."""
    if isinstance(node, dict):
        out: dict[str, Any] = {}
        for key, value in node.items():
            if key == "type" and isinstance(value, str):
                out[key] = value.lower()
            else:
                out[key] = _normalize_json_schema(value)
        return out
    if isinstance(node, list):
        return [_normalize_json_schema(item) for item in node]
    return node


def _extract_sources_from_text(text: str, seen: set[str], out: list[dict[str, str]]) -> None:
    if not text:
        return
    for title, url in _MD_LINK_RE.findall(text):
        clean_url = url.rstrip(".,;:")
        if clean_url.startswith(("http://", "https://")) and clean_url not in seen:
            seen.add(clean_url)
            out.append({"title": title.strip()[:90], "url": clean_url})
            if len(out) >= 10:
                return
    for url in _URL_RE.findall(text):
        clean_url = url.rstrip(".,;:)")
        if clean_url not in seen:
            seen.add(clean_url)
            host = re.sub(r"^https?://(www\.)?", "", clean_url).split("/", 1)[0]
            out.append({"title": host[:80] or clean_url[:80], "url": clean_url})
            if len(out) >= 10:
                return


def _invoke_agy_once(
    exe: Path,
    resolved_model: str,
    stdin_payload: str,
    *,
    json_schema: dict[str, Any] | None,
    timeout: int,
    cwd: Path | None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Execute one headless ``agy`` subprocess in an isolated temp workspace.

    Returns ``(result_dict, empty_reason)``: when ``result_dict`` is None,
    ``empty_reason`` explains why the response was empty so caller may retry.
    Raises ``RuntimeError`` on hard auth / CLI / timeout errors.
    """
    tmp_root = app_writable_root() / "cache" / "agy_runs"
    tmp_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="run_", dir=str(tmp_root)) as tmp_dir:
        work_dir = cwd if cwd is not None else Path(tmp_dir)
        work_dir.mkdir(parents=True, exist_ok=True)

        cmd = [
            str(exe),
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--disable-slash-commands",
            "--sandbox",
            "--print-timeout",
            f"{max(30, int(timeout))}s",
            "--model",
            resolved_model,
        ]
        if json_schema is not None:
            schema_path = Path(tmp_dir) / "schema.json"
            schema_path.write_text(
                json.dumps(_normalize_json_schema(json_schema), ensure_ascii=False),
                encoding="utf-8",
            )
            cmd.extend(["--json-schema", str(schema_path)])

        try:
            proc = subprocess.run(
                cmd,
                input=stdin_payload,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=max(60, int(timeout) + 30),
                cwd=str(work_dir),
                env=_clean_agy_env(),
                check=False,
                **_subprocess_kwargs(),
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(
                f"Antigravity CLI timed out after {timeout}s on '{resolved_model}'. Try a faster model or shorter query."
            ) from exc
        except OSError as exc:
            raise RuntimeError(f"Could not launch Antigravity CLI ({exc}).") from exc

    result_obj: dict[str, Any] | None = None
    delta_chunks: list[str] = []
    sources: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    web_tool_used = False

    for raw_line in (proc.stdout or "").splitlines():
        line = raw_line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(ev, dict):
            continue
        ev_type = ev.get("event")
        if ev_type == "step_update":
            step = ev.get("step_update") or {}
            if isinstance(step, dict):
                delta = step.get("text_delta")
                if isinstance(delta, str) and delta:
                    delta_chunks.append(delta)
                elif step.get("step_type") == "agent_response":
                    for alt_key in ("text", "content", "response"):
                        alt_val = step.get(alt_key)
                        if isinstance(alt_val, str) and alt_val.strip():
                            delta_chunks.append(alt_val)
                            break
                tool_name = str(step.get("tool_name") or "").lower()
                if "search" in tool_name or "web" in tool_name or "fetch" in tool_name:
                    web_tool_used = True
                tool_info = step.get("tool_info")
                if isinstance(tool_info, dict):
                    _extract_sources_from_text(
                        str(tool_info.get("output") or ""), seen_urls, sources
                    )
        elif ev_type == "result":
            res = ev.get("result")
            if isinstance(res, dict):
                result_obj = res
        elif "status" in ev and ("response" in ev or "error" in ev):
            result_obj = ev

    if result_obj is None:
        stderr_hint = (proc.stderr or "").strip()
        if (
            "authentication required" in stderr_hint.lower()
            or "not authenticated" in stderr_hint.lower()
        ):
            raise RuntimeError(
                "Antigravity CLI requires login. Run 'agy' once in PowerShell to sign in to your Antigravity account."
            )
        if proc.returncode != 0:
            detail = stderr_hint[:280] or f"exit code {proc.returncode}"
            raise RuntimeError(f"Antigravity CLI failed: {detail}")
        fallback_text = "".join(delta_chunks).strip()
        if not fallback_text:
            return None, f"Antigravity CLI returned an empty response for '{resolved_model}'."
        _extract_sources_from_text(fallback_text, seen_urls, sources)
        return (
            {
                "text": fallback_text,
                "structured_output": None,
                "model": resolved_model,
                "sources": sources,
                "usage": {},
                "web_used": web_tool_used,
            },
            None,
        )

    status = str(result_obj.get("status") or "").upper()
    if status and status != "SUCCESS":
        err = str(result_obj.get("error") or (proc.stderr or "").strip() or f"status={status}")
        if "authentication" in err.lower():
            raise RuntimeError(
                "Antigravity CLI requires login. Run 'agy' once in PowerShell to sign in."
            )
        raise RuntimeError(f"Antigravity CLI error ({resolved_model}): {err[:320]}")

    structured = result_obj.get("structured_output")
    text = str(
        result_obj.get("response") or result_obj.get("text") or "".join(delta_chunks) or ""
    ).strip()
    if not text and structured is not None:
        text = json.dumps(structured, ensure_ascii=False)
    if not text:
        return None, f"Antigravity CLI returned an empty response for '{resolved_model}'."

    _extract_sources_from_text(text, seen_urls, sources)
    return (
        {
            "text": text,
            "structured_output": structured,
            "model": resolved_model,
            "sources": sources,
            "usage": result_obj.get("usage") if isinstance(result_obj.get("usage"), dict) else {},
            "web_used": web_tool_used,
        },
        None,
    )


def run_agy_prompt(
    prompt: str,
    *,
    model: str | None = None,
    json_schema: dict[str, Any] | None = None,
    timeout: int = 240,
    cwd: Path | None = None,
    retry_on_empty: bool = True,
) -> dict[str, Any]:
    """Execute a single headless prompt through local ``agy`` CLI using Antigravity credits.

    Uses ``--input-format stream-json --output-format stream-json`` inside an isolated temp
    working directory so concurrent model runs never collide. If an attempt returns an empty
    response (e.g. ``--json-schema`` + tool-calling edge case on xhigh reasoning models), it
    automatically retries once on the exact same model without ``--json-schema``.
    """
    exe = find_agy_executable()
    if exe is None:
        raise RuntimeError(
            "Antigravity CLI ('agy') was not found on this machine. "
            "Install/sign in to Antigravity CLI or switch AI Engine to Google Gemini API."
        )

    resolved_model = (model or "").strip() or DEFAULT_AGY_MODEL

    stdin_payload = (
        json.dumps(
            {"event": "user", "message": {"content": prompt}},
            ensure_ascii=False,
        )
        + "\n"
    )

    result, empty_err = _invoke_agy_once(
        exe,
        resolved_model,
        stdin_payload,
        json_schema=json_schema,
        timeout=timeout,
        cwd=cwd,
    )
    if result is not None:
        return result

    if retry_on_empty:
        # Retry once on the exact same model without --json-schema to bypass structured-output
        # + web-search empty-turn edge cases on high/xhigh reasoning models.
        retry_result, retry_err = _invoke_agy_once(
            exe,
            resolved_model,
            stdin_payload,
            json_schema=None,
            timeout=timeout,
            cwd=cwd,
        )
        if retry_result is not None:
            return retry_result
        empty_err = retry_err or empty_err

    raise RuntimeError(
        empty_err or f"Antigravity CLI returned an empty response for '{resolved_model}'."
    )
