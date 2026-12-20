"""可选、本地、隐私最小化的运行遥测。

原则（见 README「遥测与隐私」）：
- **默认关闭（opt-in）**：只有显式开启才记录。
- **仅本地存储**：写 ``~/.ailang/telemetry.jsonl``，不联网、不回传。
- **最小化字段**：只记匿名运行指标；绝不收集源码/路径/题干/答案/API key。
- **用户可控**：随时查看开关与计数、清空、导出后自愿分享。

开启方式（任一）：
- 环境变量 ``AILANG_TELEMETRY=1``
- 配置文件 ``~/.ailang/telemetry.json`` 中 ``{"enabled": true}``
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

# 允许记录的事件字段白名单（防止误存敏感信息）。
_ALLOWED_FIELDS = frozenset(
    {"ts", "event", "duration_ms", "ok", "error_code", "model", "tokens"}
)


def telemetry_dir() -> Path:
    """遥测文件目录（可用 AILANG_TELEMETRY_DIR 覆盖，便于测试/隔离）。"""
    override = os.environ.get("AILANG_TELEMETRY_DIR")
    return Path(override).expanduser() if override else Path.home() / ".ailang"


def events_path() -> Path:
    return telemetry_dir() / "telemetry.jsonl"


def config_path() -> Path:
    return telemetry_dir() / "telemetry.json"


@dataclass(frozen=True)
class TelemetryEvent:
    """一条匿名运行指标。字段固定，杜绝任意内容写入。"""

    event: str
    duration_ms: int = 0
    ok: bool = True
    error_code: str | None = None
    model: str | None = None
    tokens: int = 0
    ts: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        # 白名单兜底：只保留允许字段。
        return {k: v for k, v in data.items() if k in _ALLOWED_FIELDS}


class TelemetryStore:
    """本地遥测存储。默认关闭；开启时也只追加匿名指标。"""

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
        """记录一条事件；未开启时静默跳过。返回是否实际写入。"""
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
        """导出全部事件（供用户自愿分享）。"""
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
        """清空本地事件，返回被清除的条数。"""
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
