# ailang — 面向 AI 读写的外挂式语义语言

以 AI 为第一读者和第一作者，人只做审核与理解。作为**外挂层**接入宿主语言（Python 优先），复用其生态与特长，不另起炉灶。

> **定位**：目标是**辅助 AI 开发**，发挥开源特性发布到开源平台帮助其他开发者与 agent——不是为了解决某个学生自用项目的问题。服务对象是真实、长期演化、多人/多 agent 参与的代码库。
>
> **给后续 AI 的提醒**：见设计文档的「给后续 AI 的提醒（项目定位与反自欺清单）」一节。三句话摘要：① A/B 验证要固定变量、换模型重测，不是跑两次看感觉；② 自己的小项目没出现语义腐烂 ≠ 问题不存在；③ pytest 全绿只证明代码没写错，不证明语义层让 AI 更准更快——核心假设必须靠实验验证。

## 定位

- **给 AI 读**：函数/API 级结构化语义（契约、依赖、副作用、设计决策），不靠自然语言注释猜测。
- **给 AI 写**：语法规整、错误机器可读，AI 能自动修复。
- **双模式**：严格模式（全 AI 编程，契约必须验证通过、不允许"仅假定"义务）/ 宽松模式（AI 提速，"仅假定"义务标 WARNING 供人审核）。
- **契约可信**：契约与实现分步生成、经测试交叉验证，义务三态（已证明 / 运行时检查 / 仅假定），空洞契约报警。
- **核心差异**：可挂到现有代码库，从任意函数渐进外挂语义——这是相对 Onus 的关键优势。
- **AI 维护**：语义层由 AI 随代码变更自动增量更新，人只看差异。
- **多语言外挂**：宿主语言负责执行，语义层只负责让 AI 读懂和写对。

## 功能清单（全部已实现）

### P0（MVP 核心）
| 模块 | 功能 | 依据 |
|---|---|---|
| `diagnostics.py` | 机器可读错误协议（结构化 JSON 诊断、严重度过滤、修复建议） | Rust 诊断 + Dafny 验证反馈 |
| `contracts.py` | 函数级契约验证（前置/后置/不变量）+ 自动修复闭环 | Dafny/Lean/AlphaVerus |
| `trust.py` | 契约可信机制：义务三态、分步生成、交叉验证、空洞契约报警 | Onus 三态义务 + Calor 分析 |
| `effects.py` | Effect 标注（副作用显式化、访问控制、并行冲突分析） | Quasar (COLM 2026) |
| `constraints.py` | 约束解码语法（编译 JSON Schema / 正则、校验 AI 语义层输出；**仅语义层，不约束宿主代码**） | LMQL / Outlines / Guidance |

### P1
| 模块 | 功能 | 依据 |
|---|---|---|
| `uncertainty.py` | 不确定性量化（绑定义务三态 + 置信度 + 审核队列，高亮"仅假定"/低置信） | Quasar conformal prediction |
| `consistency.py` | 一致性守护（重新独立比对源码指纹，检测语义层漂移） | AOCI + arXiv:2607.25431 |
| `query.py` | 结构化查询（按依赖/effect 查询，可复现） | AOCI 探索可复现 |

### P2
| 模块 | 功能 | 依据 |
|---|---|---|
| `taskview.py` | 任务条件化视图（按标签切片语义） | Addy Osmani 对 AGENTS.md 的分析 |
| `tokenopt.py` | Token 优化语法（紧凑编码 + 人审核美化渲染） | SimPy (ISSTA'24) |
| `crosslang.py` | 跨语言统一语义 IR（多宿主发射 + 平台支持） | BAML 多语言 client |
| `history.py` | 语义演化历史（决策版本与理由） | 由 ASE 2026 注释误导推导 |

## 快速开始

```bash
python3 -m venv .venv
.venv/bin/pip install pytest -i https://pypi.tuna.tsinghua.edu.cn/simple
.venv/bin/python -m pytest tests/ -q
```

## 示例

```python
from ailang.contracts import Contract, ContractVerifier
from ailang.diagnostics import DiagnosticStream

# 契约验证 + 自动修复闭环
contract = Contract("add", postconditions=[lambda r, a, b: r == a + b])
result = ContractVerifier().repair(
    lambda a, b: a - b,  # AI 写错的版本
    contract,
    args=(2, 3),
    fixer=lambda diags, fn: (lambda a, b: a + b),
)
assert result.outcome.value == "fixed"
```

```python
from ailang.trust import ContractSource, Obligation, ObligationState, TrustChecker

# 契约可信检查：严格模式拒绝"仅假定"义务
contract = ContractSource(
    function="fetch",
    obligations=(
        Obligation("post", ObligationState.PROVED),
        Obligation("network-safe", ObligationState.ASSUMED),
    ),
)
result = TrustChecker(strict=True).check(contract)
assert result.trusted is False  # ERROR：仅假定不被严格模式接受
assert result.diagnostics[0].code.value == "CONTRACT_UNTRUSTED"
```

## 验证实验（进行中）

`experiments/` 是 MVP 核心假设的评测脚手架（不依赖 API key）：

- `metrics.py`：解决率 / 定位 IoU / token 成本统计，按 A/B 组和模型分组对比（换模型重测）。
- `tasks.json`：5 个实验任务，标准答案来自 `tg-search` 项目 AI 链路的源码分析。
- `check_tasks.py`：任务清单自检。
- `smoke_ark.py` / `probe_models.py`：豆包 API 冒烟（只读 `.env`，不打印密钥）。

跑实验前先配置 `.env`（`ARK_API_KEY` / `ARK_BASE_URL` / `ARK_MODEL`），`.env` 已被 git 忽略。

## 设计文档

见 [docs/superpowers/specs/2026-12-19-ai-language-design.md](docs/superpowers/specs/2026-12-19-ai-language-design.md)。
