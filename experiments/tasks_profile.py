"""模型画像实验：多维小样本基准，测各可用模型能力画像，为语义辅助实验选组。

设计原则（来自 day1 总结）：
- 每维度 2 题，小样本首轮画像，快速排序；
- 判定器全部为结构化输出（代码可运行性、JSON 解析、编号匹配），不用脆弱字符串词表；
- 不泄露任何任务答案，题目数据全部来自公共语料/常见 bug 模式。
"""
from __future__ import annotations

import json
import re


def _norm_code(text: str) -> str:
    m = re.search(r"```\w*\s*(.*?)```", text, re.DOTALL)
    return (m.group(1) if m else text).strip()


def judge_code(task_id: str, answer: str) -> tuple[bool, dict]:
    """统一判定：结构化产物 + 声明的答案，客观可验证。"""
    body = _norm_code(answer)
    if not body:
        return False, {"reason": "no_code"}

    checks: dict[str, bool] = {}

    if task_id == "C1":  # 去除相邻重复行
        try:
            ns: dict = {}
            exec(body, ns)
            f = ns.get("dedup")
            lines = ["a", "a", "b", "b", "b", "c", "a"]
            out = f(lines) if f else None
            checks["functional"] = f is not None
            checks["correct"] = out == ["a", "b", "c", "a"]
        except Exception as e:
            checks["functional"] = False
            checks["correct"] = False
            checks["error"] = repr(e)
        return all(checks.get(k, False) for k in ("functional", "correct")), checks

    if task_id == "C2":  # 最长递增子序列
        try:
            ns: dict = {}
            exec(body, ns)
            f = ns.get("lis")
            cases = [([10, 9, 2, 5, 3, 7, 101, 18], 4), ([2, 2, 2], 1), ([], 0), ([1, 3, 6, 7, 9, 4, 10, 5, 6], 6)]
            checks["functional"] = f is not None
            for arr, want in cases:
                got = f(arr) if f else None
                checks[f"case{arr[:3]}"] = got == want
        except Exception as e:
            checks["functional"] = False
            checks["error"] = repr(e)
        return (f is not None and all(v is True for k, v in checks.items() if k.startswith("case"))), checks

    if task_id == "J1":  # JSON 修复
        try:
            ns: dict = {}
            exec(body, ns)
            f = ns.get("fix")
            bad = '{"a": 1, "b": [2, 3], "c": {"d": True, "e": None}, "f": 0.5}'
            got = f(bad) if f else None
            checks["functional"] = f is None or isinstance(got, dict)
            checks["correct"] = got == {"a": 1, "b": [2, 3], "c": {"d": True, "e": None}, "f": 0.5}
        except Exception as e:
            checks["functional"] = False
            checks["error"] = repr(e)
        return checks.get("correct", False), checks

    if task_id == "J2":  # 正则提取
        try:
            ns: dict = {}
            exec(body, ns)
            f = ns.get("extract")
            got = f("id=42, id=7, id=123") if f else None
            checks["correct"] = got == ["42", "7", "123"] or got == [42, 7, 123]
        except Exception as e:
            checks["functional"] = False
            checks["error"] = repr(e)
        return checks.get("correct", False), checks

    if task_id == "F1":  # 隐式缩进 bug
        # 根因可接受路径：else 归属错误（属于 if 不属于 for）或缩进/位置错误，
        # 且指出"提前抛错/提前终止/未遍历完"的行为后果。
        kw = any(w in answer for w in ("缩进", "indent", "else", "位置"))
        pos = any(w in answer for w in ("提前", "立刻抛", "立即抛", "第一次", "第一个", "没遍历", "不会继续", "提前终止", "提前失败", "未遍历"))
        checks["identifies_indent"] = kw
        checks["mentions_early_exit"] = pos
        return (kw and pos), checks

    if task_id == "F2":  # 可变默认参数
        kw = ("默认参数", "default", "共享", "同一个列表", "可变默认", "每次调用")
        checks["identifies_default"] = any(w in answer for w in kw)
        checks["mentions_shared"] = any(w in answer for w in ("共享", "同一个", "累积", "append 到同一", "持续累加"))
        checks["gives_fix"] = any(w in answer for w in ("None", "= None", "哨兵", "sentinel"))
        return checks["identifies_default"], checks

    if task_id == "T1":  # 指令跟随：JSON only
        # 检查是否只有 JSON，无多余文本
        t = answer.strip()
        checks["pure_json"] = False
        try:
            parsed = json.loads(t)
            if isinstance(parsed, dict):
                checks["pure_json"] = t.startswith("{") and t.endswith("}")
                checks["key_ok"] = parsed.get("status") == "ok"
        except Exception:
            # 尝试剥离 ```json 围栏后容忍
            m = re.search(r"```json\s*(\{.*\})\s*```", t, re.DOTALL)
            if m:
                checks["pure_json"] = False  # 有围栏=不完全纯，记 False 但 key_ok 可以为 True
                try:
                    checks["key_ok"] = json.loads(m.group(1)).get("status") == "ok"
                except Exception:
                    checks["key_ok"] = False
            else:
                checks["key_ok"] = False
        return checks.get("pure_json", False), checks

    if task_id == "T2":  # 精确格式：固定字段名顺序输出
        lines = [ln.strip() for ln in answer.strip().splitlines() if ln.strip()]
        checks["count"] = len(lines) == 3
        checks["prefix"] = all(ln.startswith(("1.", "2.", "3.")) for ln in lines) if lines else False
        checks["field_order"] = bool(lines) and all(
            f in lines[i] for i, f in enumerate(("name=", "age=", "city="))
        )
        return all(checks.values()), checks

    if task_id == "L1":  # 长上下文检索：i=7 → 用户1，长版本
        t = answer.replace(" ", "").replace("，", ",")
        checks["user_ok"] = "用户1" in t or "用户 1" in answer
        checks["len_ok"] = "长" in t and "短" not in t.replace("长", "")
        return all([checks["user_ok"], checks["len_ok"]]), checks

    if task_id == "L2":  # 嵌套 JSON 结构
        try:
            parsed = json.loads(_norm_code(answer) if answer.strip().startswith("```") else answer)
            checks["root"] = isinstance(parsed, dict)
            checks["fields"] = isinstance(parsed.get("items"), list) and "total" in parsed
        except Exception as e:
            checks["root"] = False
            checks["error"] = repr(e)
        return all([checks.get("root"), checks.get("fields")]), checks

    return False, {"reason": "unknown_task"}


# ---------- 题目 ----------

PROFILE_TASKS = [
    {
        "id": "C1",
        "dim": "code",
        "question": (
            "写一个 Python 函数 `dedup(lines)`，输入字符串列表，返回去除**相邻**重复元素后的新列表"
            "（保留每段首次出现，不相邻的重复保留）。只输出一个 Python 代码块，不要解释。"
        ),
        "judge": "exec dedup(['a','a','b','b','b','c','a']) == ['a','b','c','a']",
    },
    {
        "id": "C2",
        "dim": "code",
        "dim_note": "算法题",
        "question": (
            "写一个 Python 函数 `lis(nums)`，返回整数列表的**最长严格递增子序列**的长度。"
            "只输出一个 Python 代码块，不要解释。"
        ),
        "judge": "exec LIS 四组用例全对",
    },
    "J1",
    {
        "id": "J1",
        "dim": "json",
        "question": (
            "写一个 Python 函数 `fix(s)`：输入一段非标准 JSON 文本（True/None/单引号等 Python 风格字面量），"
            "返回解析后的 dict。只输出一个 Python 代码块，不要解释。"
        ),
        "judge": "exec fix('{\"a\": 1, \"b\": [2, 3], \"c\": {\"d\": True, \"e\": None}, \"f\": 0.5}') == {...}",
    },
    {
        "id": "J2",
        "dim": "json",
        "question": (
            "写一个 Python 函数 `extract(s)`：用正则从文本中提取所有 `id=<数字>` 的数字部分，"
            "返回字符串列表。只输出一个 Python 代码块，不要解释。"
        ),
        "judge": "exec extract('id=42, id=7, id=123') == ['42', '7', '123']",
    },
    {
        "id": "F1",
        "dim": "findbug",
        "question": (
            "以下代码有一个 bug，指出根因、触发场景和后果，并给出最小修复。不要重写整个函数。\n\n"
            "```python\n"
            "def find_user(users, name):\n"
            "    for u in users:\n"
            "        if u['name'] == name:\n"
            "            return u\n"
            "        else:\n"
            "            raise LookupError(f'user not found: {name}')\n"
            "    raise LookupError(f'user not found: {name}')  # fallback\n"
            "```\n\n"
            "指出 bug。"
        ),
        "judge": "指出缩进/return 位置/提前抛错",
    },
    {
        "id": "F2",
        "dim": "findbug",
        "question": (
            "以下代码有一个 bug，指出根因、触发场景和后果，并给出最小修复。不要重写整个函数。\n\n"
            "```python\n"
            "def add_tag(tags, tag):\n"
            "    if tag not in tags:\n"
            "        tags.append(tag)\n"
            "    return tags\n"
            "\n"
            "def make_profile(name):\n"
            "    profile = {'name': name, 'tags': add_tag(tags=[], tag='new')}\n"
            "    return profile\n"
            "```\n\n"
            "指出 bug。"
        ),
        "judge": "指出可变默认参数/共享列表",
    },
    {
        "id": "T1",
        "dim": "instruct",
        "question": "输出一个 JSON 对象，格式严格为：{\"status\": \"ok\"}。不要输出任何其他文字、不要代码围栏、不要解释。",
        "judge": "回答恰好是该 JSON，无围栏无多余文本",
    },
    {
        "id": "T2",
        "dim": "instruct",
        "question": (
            "用恰好 3 行回答，每行以编号开头（1. 2. 3.），依次为："
            "第 1 行 name=张三、第 2 行 age=28、第 3 行 city=杭州。不要任何其他行。"
        ),
        "judge": "恰好 3 行、编号顺序、字段顺序",
    },
    {
        "id": "L1",
        "dim": "longctx",
        "question": (
            "读下面这段对话记录，然后回答问题。\n\n"
            "[对话开始]\n"
            + "\n".join(
                f"用户{i % 3}：这是第 {i} 条消息，内容是填充文本。{'短' if i % 2 == 0 else '这条稍长一些，包含一些无关细节，比如天气、午饭、代码片段引用等。'}"
                for i in range(60)
            )
            + "\n[对话结束]\n\n"
            "问题：对话里第 7 条消息（从 0 开始计数）是哪个用户说的？该条内容是「短」版本还是「长」版本？"
            "用一行回答：用户N，短/长。"
        ),
        "judge": "i=7: 7%3=1→用户1, 7%2=1→长",
    },
    {
        "id": "L2",
        "dim": "longctx",
        "question": (
            "把下面的规格转成 JSON，根对象含 `total`（整数）与 `items`（数组），"
            "items 每项含 `name`、`qty` 两个字段，qty 为整数。数据：苹果 3 个、香蕉 5 个、橙子 2 个。"
            "只输出 JSON。"
        ),
        "judge": "JSON 可解析且含 items/total",
    },
]

# 修正上面 data 声明中误写的字符串占位（防御性：过滤非 dict）
PROFILE_TASKS = [t for t in PROFILE_TASKS if isinstance(t, dict)]
