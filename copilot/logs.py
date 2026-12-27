"""JSONL logging and summaries for QuickBasket Support Copilot."""

from __future__ import annotations

import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from copilot.safety import mask_pii

_SUMMARY_KEYS = (
    "messages_in",
    "messages_out",
    "tool_calls",
    "tool_errors",
    "blocked",
    "refunds_approved",
    "refunds_rejected",
    "errors",
)


def _truncate_text(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit]


def _mask_for_log(value: Any, *, key: str | None = None, event: str | None = None) -> Any:
    """Recursively mask PII in nested log values and apply text truncation rules."""
    if isinstance(value, str):
        masked = mask_pii(value)
        if key == "text":
            if event in {"message_in", "message_out"}:
                return _truncate_text(masked, 500)
            if event == "guardrail_blocked":
                return _truncate_text(masked, 200)
        return masked
    if isinstance(value, list):
        return [_mask_for_log(item, key=key, event=event) for item in value]
    if isinstance(value, tuple):
        return [_mask_for_log(item, key=key, event=event) for item in value]
    if isinstance(value, dict):
        return {str(k): _mask_for_log(v, key=str(k), event=event) for k, v in value.items()}
    return value


def _append_line(log_path: Path, line: str) -> None:
    """Append one JSONL line, falling back to temp/stderr on a read-only filesystem.

    Hosted runtimes such as Vercel mount the app directory read-only, so writing to
    `logs/copilot.jsonl` raises OSError. Logging must never break a customer request.
    """
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(line)
        return
    except OSError:
        pass
    try:
        fallback = Path(tempfile.gettempdir()) / "quickbasket-copilot.jsonl"
        with fallback.open("a", encoding="utf-8") as fh:
            fh.write(line)
    except OSError:
        print(line, end="", file=sys.stderr)


def log_event(path: str | Path, event: str, level: str = "INFO", **fields: Any) -> dict[str, Any]:
    """Append one JSONL log event and return the masked/truncated record.

    The record always includes `time`, `level`, and `event`. Personal data is masked
    in every string field (including nested dict/list values). `message_in` and
    `message_out` text fields are truncated to 500 chars; `guardrail_blocked` text
    is truncated to 200 chars. On a read-only filesystem, the masked line goes to a
    temp file or stderr instead of failing the request.
    """
    log_path = Path(path)

    record: dict[str, Any] = {
        "time": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "level": level,
        "event": event,
    }
    for key, value in fields.items():
        record[str(key)] = _mask_for_log(value, key=str(key), event=event)

    _append_line(log_path, json.dumps(record, ensure_ascii=False) + "\n")

    return record


def summarize_logs(path: str | Path) -> dict[str, int]:
    """Return exact summary counters for a JSONL log file.

    Missing files return all-zero counters. Unknown events are ignored.
    """
    summary = {key: 0 for key in _SUMMARY_KEYS}
    log_path = Path(path)
    if not log_path.exists():
        return summary

    for raw_line in log_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(entry, dict):
            continue

        event = entry.get("event")
        level = entry.get("level")

        if event == "message_in":
            summary["messages_in"] += 1
        elif event == "message_out":
            summary["messages_out"] += 1
        elif event == "tool_call":
            summary["tool_calls"] += 1
            if entry.get("ok") is False:
                summary["tool_errors"] += 1
        elif event in {"guardrail_blocked", "prompt_leak_blocked"}:
            summary["blocked"] += 1
        elif event == "approval":
            if entry.get("tool") == "issue_refund" and entry.get("pending") is not True:
                decision = entry.get("decision")
                if decision in {"approve", "auto"}:
                    summary["refunds_approved"] += 1
                elif decision == "reject":
                    summary["refunds_rejected"] += 1
        if level == "ERROR":
            summary["errors"] += 1

    return summary
