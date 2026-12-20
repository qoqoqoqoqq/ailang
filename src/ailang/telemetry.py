"""Optional, local, privacy-minimal runtime telemetry.

Principles (see the "Telemetry and Privacy" section in the README):
- **Off by default (opt-in)**: nothing is recorded unless explicitly enabled.
- **Local storage only**: writes to ``~/.ailang/telemetry.jsonl``; no network
  access, no upload.
- **Minimal fields**: anonymous runtime metrics only; source code, paths,
  prompts, answers and API keys are never collected.
- **User controlled**: inspect the switch and counts, clear, or export and
  voluntarily share at any time.

Enable via either of:
- environment variable ``AILANG_TELEMETRY=1``
- config file ``~/.ailang/telemetry.json`` with ``{"enabled": true}``
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

# Field whitelist for recorded events (guards against accidentally persisting sensitive data).
_ALLOWED_FIELDS = frozenset(
    {"ts", "event", "duration_ms", "ok", "error_code", "model", "tokens"}
)


def telemetry_dir() -> Path:
    """Telemetry directory (override with AILANG_TELEMETRY_DIR for testing/isolation)."""
    override = os.environ.get("AILANG_TELEMETRY_DIR")
    return Path(override).expanduser() if override else Path.home() / ".ailang"


def events_path() -> Path:
    return telemetry_dir() / "telemetry.jsonl"


def config_path() -> Path:
    return telemetry_dir() / "telemetry.json"


@dataclass(frozen=True)
class TelemetryEvent:
    """One anonymous runtime metric. Fields are fixed to prevent arbitrary content from being written."""

    event: str
    duration_ms: int = 0
    ok: bool = True
    error_code: str | None = None
    model: str | None = None
    tokens: int = 0
    ts: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        # Whitelist backstop: keep only allowed fields.
        return {k: v for k, v in data.items() if k in _ALLOWED_FIELDS}


class TelemetryStore:
    """Local telemetry store. Off by default; even when enabled it only appends anonymous metrics."""

    def __init__(self, *, enabled: bool | None = None) -> None:
        if enabled is None:
            enabled = self._resolve_enabled()
        self.enabled = bool(enabled)

    @staticmethod
    def _resolve_enabled() -> bool:
        env = os.environ.get("AILANG_TELEMETRY")
        if env is not None:
            return env.strip().lower() in {"1", "true", "yes", "on"}
        cfg = config_path()
        if cfg.exists():
            try:
                data = json.loads(cfg.read_text(encoding="utf-8"))
                return bool(data.get("enabled", False))
            except (OSError, ValueError, AttributeError):
                return False
        return False

    def record(self, event: TelemetryEvent) -> bool:
        """Record one event; silently skipped when disabled. Returns whether it was actually written."""
        if not self.enabled:
            return False
        path = events_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event.to_dict(), ensure_ascii=False) + "\n")
        return True

    def count(self) -> int:
        path = events_path()
        if not path.exists():
            return 0
        with path.open("r", encoding="utf-8") as fh:
            return sum(1 for line in fh if line.strip())

    def export(self) -> list[dict[str, Any]]:
        """Export all events (for voluntary sharing by the user)."""
        path = events_path()
        if not path.exists():
            return []
        result: list[dict[str, Any]] = []
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                try:
                    result.append(json.loads(line))
                except ValueError:
                    continue
        return result

    def clear(self) -> int:
        """Clear local events and return the number of removed entries."""
        events = self.export()
        path = events_path()
        if path.exists():
            path.unlink()
        return len(events)

    def status(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "event_count": self.count(),
            "storage": "local-only",
            "path": str(events_path()),
        }
