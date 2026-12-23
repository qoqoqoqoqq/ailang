# ailang — 面向 AI 读写的外挂式语义语言

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](LICENSE)
[![CI](https://github.com/qoqoqoqoqq/ailang/actions/workflows/ci.yml/badge.svg)](https://github.com/qoqoqoqoqq/ailang/actions/workflows/ci.yml)

[English](README.md) | **简体中文**

> **一句话定位** —— ailang 是一个可外挂的语义层，为 AI agent 提供现有代码库的结构化函数级知识（契约、依赖、副作用、设计决策）。AI 是这一层的第一读者和第一作者，人只做审核。
>
> **为什么存在** —— 与要求迁移到新语言/新工具链的方案不同，ailang 渐进外挂到现有代码上，不修改宿主源码；它挂载宿主语言（Python 优先，另有 TS/Rust/Go/C）复用生态，不另起炉灶。
>
> **诚实状态** —— 这是实验版第一版。核心假设——AI 维护的语义层能让 agent 更快或更准——**尚未在真实长期演化代码库上完整验证**。早期隔离实验显示收益主要来自导航效应。明确征集社区 A/B 复现：**负结果同样欢迎**。

> **许可证说明（MITNC-1.0，"MIT + No Claude"）**：本项目采用 [MITNC-1.0](LICENSE)——对所有人授予以 MIT 为基础的宽松许可，**唯独排除 Anthropic, PBC 及其关联方**（含 Claude、Claude Code、ClaudeBot、anthropic-ai 等全部产品与内部模型）：不得使用、复制、训练、微调、蒸馏、评估或以任何方式利用本项目。该条款同时构成欧盟 DSM 指令第 4(3) 条下的机器可读文本与数据挖掘（TDM）选择退出声明。注意：因排除特定主体，MITNC-1.0 不符合 OSI 开源定义，GitHub 会将其显示为自定义许可证（source-available）。

> **定位**：辅助 AI 开发，发挥开源特性帮助其他开发者与 agent——不是解决某个自用项目的问题。服务对象是真实、长期演化、多人/多 agent 参与的代码库。
>
> **本地模型场景**：语义层尤其适合辅助本地部署、能力弱于顶端闭源模型的 LLM 做编码——把客观代码骨架（函数/依赖/effect）预先喂给它们，可弥补其上下文理解与探索能力的不足。历史实验已见弱模型在无语义层时近乎 0% 完成率、给语义层后接近 100%（见下方实验证据），但**这一场景尚未针对本地模型专项验证**。
>
> **反自欺清单**（详见[设计文档](docs/superpowers/specs/2026-12-19-ai-language-design.md)「给后续 AI 的提醒」）：① A/B 验证要固定变量、换模型重测；② 小项目没出现语义腐烂 ≠ 问题不存在；③ pytest 全绿只证明代码没写错，**不证明语义层让 AI 更准更快**。

## 核心差异

- **可挂现有代码库**：从任意函数渐进外挂语义，不修改宿主源码——这是相对 Onus 的关键优势。提供真实 Python AST adapter（`adapter.py`）与 TS/Rust/Go/C 的 tree-sitter adapter（`multilang.py`）。
- **给 AI 读**：函数/API 级结构化语义（契约、依赖、副作用、设计决策）。
- **给 AI 写**：语法规整、错误机器可读，AI 能自动修复。
- **契约可信**：义务三态（已证明 / 运行时检查 / 仅假定）、严格/宽松双模式、空洞契约报警。
- **AI 维护**：语义层由 AI 随代码变更增量更新，人只看差异；一致性守护独立校验漂移。

## 三个入口（共享同一内核）

所有入口都调用统一的 HTTP 内核 `ailang-server`，避免逻辑分叉、保证口径一致：

| 入口 | 状态 | 启动方式 | 说明 |
|---|---|---|---|
| **本地 Web 应用** | ✅ 可用 | `ailang-server --ui` → `/gui` | NiceGUI 挂在现有 FastAPI 内核上，查看函数/依赖/effect、漂移可视化 |
| **Agent Skill 包** | ✅ 可用 | 加载 `skills/ailang/` | 标准 `SKILL.md`（agentskills 规范）+ 脚本，供 Claude Code / DSH / Cursor 等 agent 加载调用 |
| **编辑器接口** | ✅ 可用 | `ailang-lsp --root <path>` | pygls LSP 服务（hover 显示语义骨架）+ HTTP/OpenAPI；具体插件留给社区 |
| **MCP 工具层** | ✅ 可用 | `ailang-mcp` | 薄 stdio JSON-RPC 2.0 工具层（parse/query/schema/budget），业务逻辑零分叉；供 MCP 客户端挂载 |

宿主语言支持：Python（标准库 `ast`）、TypeScript/TSX、Rust、Go、C（tree-sitter，可选依赖 `pip install -e '.[multilang]'`）。`/api/parse` 默认按扩展名自动探测主语言，也可显式传 `language`（`python`/`typescript`/`rust`/`go`/`c`）。语义契约的 LLM 补全留了 `ContractEnricher` 扩展点，尚未实现。

### P1 级增强能力（已落地）

在「三入口可用 MVP」之上，ROADMAP 的 P1 级（借鉴架构 / 补强差异点）六项能力已全部实现，均经统一内核暴露、零逻辑分叉：

| 能力 | 模块 | 内核端点 | 说明 |
|---|---|---|---|
| 契约可信补强 | `ledger.py` | `POST /api/ledger` | 义务三态账本（checked/skipped/unknown，缺验证环境绝不算 proved）+ 两级空洞 + 契约放宽反作弊（`CONTRACT_WEAKENED`） |
| 跨语言稳定 symbol ID | `symbols.py` | `POST /api/symbols` | `ailang:<lang>:<path>:<name>:<role>` 锚点，区分重命名/移动/真漂移/增删，重命名用指纹 Jaccard 弱证据 |
| 漂移可视化架构 | `drift_report.py` | `POST /api/drift-report` | 借鉴 Evidently 三层（Report/Test Suite/时间线），历史漂移可 diff，输出 SARIF 子集供编辑器复用 |
| effect 规则外置 | `effect_rules.py` | `GET /api/effect-rules`、`POST /api/effect-rules/match` | `rules/effects.yaml` 可读规则文件，纯标准库解析无新依赖，口径与 adapter 对齐 |
| MCP 工具层 | `mcp_server.py` | `ailang-mcp` | 薄 stdio JSON-RPC 2.0，四工具只读注解，业务直调内核函数不经 HTTP |
| Skeleton + 按需 hydrate | `schema.py` | `POST /api/schema` | 骨架作默认上下文，按函数名展开完整语义（此能力在 P0 三项中先行落地，此处归并记录） |

## 安装

```bash
# 核心库（含 HTTP 内核）
pip install -e .

# 跑实验脚本（需要 openai / pytest）
pip install -e '.[experiments]'

# 开发
pip install -e '.[dev]'

# 多语言解析（TS/Rust/Go/C）
pip install -e '.[multilang]'

# 本地 Web UI
pip install -e '.[webui]'

# 编辑器 LSP 接口
pip install -e '.[lsp]'

# 全部
pip install -e '.[all]'
```

要求 Python ≥ 3.11。国内网络建议加 `-i https://pypi.tuna.tsinghua.edu.cn/simple`。

## 快速开始

```bash
# 1. 在现有项目冷启动语义层（只读源码，不改宿主项目）
cd /path/to/your/existing-project
ailang-init .                      # 生成 .ailang/semantic-layer.json + .md

# 2. 启动内核
ailang-server --host 127.0.0.1 --port 8765

# 3. 解析一个真实 Python 项目（另一个终端）
curl -X POST http://127.0.0.1:8765/api/parse \
  -H 'Content-Type: application/json' \
  -d '{"root": "/absolute/path/to/your/python/project"}'

# 4. 结构化查询：谁调用了 helper
curl -X POST http://127.0.0.1:8765/api/query \
  -H 'Content-Type: application/json' \
  -d '{"field": "dependencies", "op": "contains", "value": "helper"}'

# 5. 显式解析一个 TypeScript 项目（也可省略 language 自动探测）
curl -X POST http://127.0.0.1:8765/api/parse \
  -H 'Content-Type: application/json' \
  -d '{"root": "/absolute/path/to/your/ts/project", "language": "typescript"}'
```

### 语义层文件（冷启动与持久化）

`ailang-init` 在任何现有项目里生成 `.ailang/` 目录，**不修改宿主源码、不要求迁移或重写项目**：

| 文件 | 角色 | 说明 |
|---|---|---|
| `semantic-layer.json` | **唯一权威源** | 机器读写、AI 增量更新、可 diff、可校验；程序只读它 |
| `semantic-layer.md` | 人审核视图 | 从 JSON 确定性渲染，标注「自动生成，勿手动编辑」；手改会被下次 sync 覆盖 |

服务重启后，`query` / `check-drift` 会优先从 `.ailang/` 加载，语义层不丢失。`/api/parse` 加 `"persist": true` 可在解析时直接落盘。这一设计兼顾「机器友好可 diff」与「人可读可审核」，与 `tokenopt.py` 的紧凑编码/美化渲染思路一致。

接口契约见自动生成的 `/openapi.json`。完整端点：`/health`、`/api/parse`、`/api/query`、`/api/check-drift`、`/api/budget`、`/api/schema`，P1 级新增 `/api/symbols`、`/api/effect-rules`、`/api/effect-rules/match`、`/api/drift-report`、`/api/ledger`，以及遥测的 `/api/telemetry/status|export|clear`。

### 三个入口各自用法

```bash
# ① 本地 Web UI（需 pip install -e '.[webui]'）
ailang-server --ui                     # 打开 http://127.0.0.1:8765/gui/
#   输入项目根目录 → 点「解析项目」→ 查看函数表与漂移面板

# ② Agent Skill（需内核在运行；脚本仅用 stdlib）
#   把 skills/ailang/ 目录加载到支持 Agent Skills 的 agent，或手动：
export AILANG_KERNEL_URL=http://127.0.0.1:8765
python skills/ailang/scripts/ailang.py parse /abs/path/to/project
python skills/ailang/scripts/ailang.py query --field effects --op contains --value network

# ③ 编辑器 LSP（需 pip install -e '.[lsp]'）
ailang-lsp --root /abs/path/to/project  # stdio JSON-RPC，编辑器挂载；hover 显示语义骨架
```

### 端到端 demo

不依赖任何服务与 API key，clone 后即可跑通「解析 → 查询 → 漂移 → 诊断」：

```bash
python examples/end_to_end.py
```

## 库用法示例

```python
from ailang.contracts import Contract, ContractVerifier
from ailang.diagnostics import DiagnosticStream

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

## 功能清单（18 个模块，全部已实现）

<details>
<summary>P0（MVP 核心）</summary>

| 模块 | 功能 | 依据 |
|---|---|---|
| `diagnostics.py` | 机器可读错误协议（结构化 JSON 诊断、严重度过滤、修复建议） | Rust 诊断 + Dafny 验证反馈 |
| `contracts.py` | 函数级契约验证（前置/后置/不变量）+ 自动修复闭环 | Dafny/Lean/AlphaVerus |
| `trust.py` | 契约可信机制：义务三态、分步生成、交叉验证、空洞契约报警 | Onus 三态义务 + Calor |
| `effects.py` | Effect 标注（副作用显式化、访问控制、并行冲突分析） | Quasar (COLM 2026) |
| `constraints.py` | 约束解码语法（校验 AI 语义层输出；**仅语义层，不约束宿主代码**） | LMQL / Outlines / Guidance |

</details>

<details>
<summary>P1 / P2</summary>

| 模块 | 功能 | 依据 |
|---|---|---|
| `uncertainty.py` | 不确定性量化（绑定义务三态 + 置信度 + 审核队列） | Quasar conformal prediction |
| `consistency.py` | 一致性守护（独立比对源码指纹，检测语义层漂移） | AOCI + arXiv:2607.25431 |
| `query.py` | 结构化查询（按依赖/effect 查询，可复现） | AOCI |
| `taskview.py` | 任务条件化视图（按标签切片语义） | Addy Osmani 对 AGENTS.md 的分析 |
| `tokenopt.py` | Token 优化语法（紧凑编码 + 人审核美化渲染） | SimPy (ISSTA'24) |
| `crosslang.py` | 跨语言统一语义 IR（多宿主发射 + 平台支持） | BAML |
| `history.py` | 语义演化历史（决策版本与理由） | ASE 2026 注释误导推导 |

</details>

<details>
<summary>架构补强（P1 级）</summary>

| 模块 | 功能 | 依据 |
|---|---|---|
| `ledger.py` | 契约账本三态对账 + 两级空洞 + 反作弊放宽检测 | Onus ledger + vacuity |
| `symbols.py` | 跨语言稳定 symbol ID + 重命名/移动/漂移分类 | SCIP `symbol:role` |
| `drift_report.py` | 漂移 Report/Test Suite/时间线 + SARIF 子集 | Evidently 三层架构（只借结构） |
| `effect_rules.py` | effect 规则外置、纯标准库解析 | ast-grep YAML 规则 |
| `mcp_server.py` | 薄 stdio MCP 工具层（零逻辑分叉） | MCP 双传输 |
| `server.py` / `webui.py` / `lsp.py` | 统一 HTTP 内核 + 三入口适配器 | 调研 §3/§6 |

</details>

## 实验证据（诚实版）

`experiments/results/*.md` 是核心假设的评测报告。核心假设 = **AI 维护的语义层能让 agent 更快或更准地完成任务**。

| 场景 | 结论 | 关键数字 |
|---|---|---|
| 探索 / 盲定位 | ✅ 初步正向证据，跨模型复现 | A 0% → B2 55–80% → B/BC ~100%；反泄漏后净胜普通 API 文档 +6(ds)/+3(glm) |
| 多轮探索「快」 | ⚠️ 部分成立，token 开销正在修复 | 平均轮次 3.4→2.4（−29%）；全量语义层语境开销 +46%（2424→3530）——2026-12-22 已用默认 minimal + 预算 top-N + 按需 hydrate 从语境侧消除根因（首轮语境 465 vs 909 token，−49%），部分复测显示同方向的总 token 节省 |
| 语义层腐化闭环 | ✅ 机器兜底可靠 | 机器 8/8 检出（含自报更新成功的静默腐化），AI 修复建议 40/40 可操作 |
| 给源码的审查 / 缺失型缺陷 | ❌ 无增量甚至略负 | realbugs 系列裸清单 ≥ 完整层；multibugs 中 glm-5-3-flash B 62% < A 75% |

**必须知道的局限**：
- 样本量小（多为 5–15 题）、单一自建样本项目、部分模型额度中断；核心假设**尚未在真实长期演化代码库上完整验证**。
- 历史 FAIL 率是「字符级词表判定率」：LLM 复判发现 238 条 FAIL 中 38.7% 是词表冤案；同权重端点重测仍待办。
- 领域错配有负迁移风险（语义层需带适用范围元数据）。

**详见**：[实验报告索引](experiments/results/) 与 [LLM 裁判重测计划](experiments/results/llm-judge-reweight-plan.md)。

## 需要社区帮忙

第一版是实验版，下面几件事最需要贡献者（详见 GitHub Issues 的 `help wanted` 标签）：
1. **扩样本验证（众包 A/B）**：用你自己的代码库和模型跑三组对照——裸源码 / 裸符号清单 / 完整语义层——提交脱敏结果包（须填 `--model` 模型名）。工具链与三步指南见 [众包 A/B 参与指南](docs/community-ab.md)（`python -m experiments.community.cli --help`）。**可正可负都欢迎**：核心假设尚未验证，隔离实验已发现「收益主要来自导航效应，语义机制暂无增量证据」，众包正是要区分这两者。结果通过 GitHub issue / PR 提交（无自动回传）；**尤其欢迎本地部署模型的参与**——云端旗舰模型本身可能从裸源码推断出语义，而本地中小模型从显式语义层获得的帮助会不会更大，这是一个待验证的开放问题，不是预设结论。
2. **同权重端点重判**：完成 LLM 裁判的 8 项遗留复判。
3. **Python adapter 增强**：让 AST adapter 支持更复杂的项目结构与契约推断。
4. **编辑器插件**：基于 HTTP/LSP 接口做 VS Code / JetBrains 插件。
5. **Token 成本控制**：语境侧 +46% 开销已通过「默认 minimal + 预算 top-N + 按需 hydrate」纪律处理（见 `ailang` 技能）；完整 A/B 复测仍受模型额度限制。注意：不要把语义层交给有损压缩。

## 遥测与隐私（可选、默认关闭）

为了改进实验与工具，软件可以记录**匿名运行指标**——但完全由你决定：

- **默认关闭**：不开启就完全不记录、不联网。
- **仅本地存储**：开启后只写到 `~/.ailang/telemetry.jsonl`，软件**从不联网上传**。
- **最小化字段**：只记录事件名、耗时、成功/失败、错误码类别、模型名、token 数。**绝不收集**源码内容、文件路径、题干、模型答案原文、API key 或环境变量。
- **你随时可控**：查看开关与计数、清空、导出后自愿决定是否分享。

开启方式（任一）：
```bash
export AILANG_TELEMETRY=1            # 环境变量
# 或在 ~/.ailang/telemetry.json 写 {"enabled": true}
```

查看 / 导出 / 清空：
```bash
curl http://127.0.0.1:8765/api/telemetry/status
curl http://127.0.0.1:8765/api/telemetry/export
curl -X DELETE http://127.0.0.1:8765/api/telemetry/clear
python experiments/export_telemetry.py -o my-metrics.json   # 导出后自行检查再决定是否分享
```

## 开发

```bash
.venv/bin/python -m pytest tests/ -q          # 504 tests
.venv/bin/python -m pytest tests/ -q --cov=ailang  # 18 模块
```

## 参与贡献

见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 设计文档

见 [docs/superpowers/specs/2026-12-19-ai-language-design.md](docs/superpowers/specs/2026-12-19-ai-language-design.md)。

## 技能触发设计与适配

技能触发词的设计方法论、去标识盲测流程与跨平台/语言适配规则，供 AI agent 与贡献者参考：
[docs/skill-trigger-design-and-adaptation.md](docs/skill-trigger-design-and-adaptation.md)。

## 记忆层 × 语义层配合

不同人/团队可能使用不同记忆插件或记忆文件格式。分工原则、窄注入与检索式配置、以及任意记忆层的接入方法见
[docs/memory-layer-integration.md](docs/memory-layer-integration.md)。
