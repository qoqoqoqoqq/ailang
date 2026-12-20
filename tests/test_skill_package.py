"""Agent Skill 包结构与脚本测试。"""

from __future__ import annotations

import importlib.util
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent / "skills" / "ailang"


def test_skill_md_frontmatter():
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert text.startswith("---\n")
    head = text.split("---", 2)[1]
    assert "name: ailang" in head
    assert "description:" in head


def test_resources_exist():
    assert (SKILL_DIR / "scripts" / "ailang.py").exists()
    assert (SKILL_DIR / "references" / "diagnostic-codes.md").exists()
    assert (SKILL_DIR / "references" / "api-contract.md").exists()


def test_script_importable_and_parser():
    spec = importlib.util.spec_from_file_location(
        "ailang_skill_script", SKILL_DIR / "scripts" / "ailang.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    args = mod.build_parser().parse_args(["query", "--field", "effects", "--op", "contains", "--value", "network"])
    assert args.field == "effects"
    assert args.value == "network"
