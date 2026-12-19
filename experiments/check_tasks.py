"""任务清单自检：JSON 合法 + 字段齐全 + 任务 id 唯一。"""
from __future__ import annotations

import json
from pathlib import Path

path = Path(__file__).with_name("tasks.json")
data = json.loads(path.read_text(encoding="utf-8"))

required = {"id", "type", "question", "expected_answer", "judge", "expected_locations"}
ids: set[str] = set()
for task in data["tasks"]:
    missing = required - task.keys()
    assert not missing, f"{task.get('id')}: 缺字段 {missing}"
    assert task["id"] not in ids, f"重复 id: {task['id']}"
    ids.add(task["id"])

print(f"[OK] {len(ids)} 个任务，id={sorted(ids)}，字段齐全，JSON 合法")
