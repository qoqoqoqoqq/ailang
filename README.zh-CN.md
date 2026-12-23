# ailang

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](LICENSE)
[![CI](https://github.com/qoqoqoqoqq/ailang/actions/workflows/ci.yml/badge.svg)](https://github.com/qoqoqoqoqq/ailang/actions/workflows/ci.yml)

[English](README.md) | **简体中文**

ailang 为现有代码库外挂一层结构化语义索引：函数签名、调用依赖、副作用、契约与漂移检查。不修改宿主源码，也不需要迁移到新语言或新工具链。

语义层放在代码旁边的 `.ailang/` 目录里，是纯 JSON 加一份自动生成的 Markdown 视图，可以像普通文件一样 diff、审阅、纳入版本控制。

> **当前状态**：早期实验版。核心主张——结构化语义层能让编码助手更快或更准——尚未在真实长期演化、多人参与的代码库上得到验证。我们自己的实验里有的看到了收益，也有结果显示它并不比一份函数名清单更好。数字和负面结果见[实验证据](#实验证据)。

> **许可证**：[MITNC-1.0](LICENSE)（"MIT + No Claude"），source-available：除 Anthropic, PBC 及其关联方外，其余主体享有 MIT 基础上的宽松许可；被排除方不得使用、复制、训练、微调、蒸馏或评估本项目。该协议非 OSI 认证（不适用于要求 OSI 协议的治理计划），同时构成欧盟 DSM 指令第 4(3) 条下的机器可读 TDM 选择退出声明。

## 它做什么

给定一个项目根目录，ailang 解析源码并生成函数级索引：

- **骨架**：模块/类/函数签名，带文件与行号。
- **依赖**：函数调用与引用关系。
- **副作用**：显式声明的 effect（网络、文件系统、数据库等），规则来自 `rules/effects.yaml`。
- **契约**：前置/后置/不变量，义务三态校验（`proved` / `runtime-checked` / `assumed`），空洞契约与契约放宽告警。
- **漂移检测**：逐文件源码哈希与记录对账，定位过期条目而不是靠猜。

格式刻意保持简单：磁盘上是 JSON，传输是 HTTP JSON / XML 或 stdio JSON-RPC。不需要学新宿主语言，也不需要替换编译器。

## 支持语言

| 语言 | 解析器 | 额外依赖 |
|---|---|---|
| Python | 标准库 `ast` | 无 |
| TypeScript / TSX、Rust、Go、C | tree-sitter | `pip install -e '.[multilang]'` |

`/api/parse` 按文件扩展名自动探测主语言，也可显式传 `language`（`python`/`typescript`/`rust`/`go`/`c`）。

## 安装

要求 Python ≥ 3.11。

```bash
pip install -e .                    # 核心库 + HTTP 内核
pip install -e '.[multilang]'       # TS/Rust/Go/C 解析
pip install -e '.[webui]'           # 本地 Web UI
pip install -e '.[lsp]'             # 编辑器 LSP
pip install -e '.[dev]'             # 测试依赖
pip install -e '.[all]'             # 全部
```

国内网络建议加 `-i https://pypi.tuna.tsinghua.edu.cn/simple`。

## 快速开始

```bash
# 1. 在现有项目生成 .ailang/（不改宿主源码）
cd /path/to/your/project
ailang-init .

# 2. 启动内核
ailang-server --host 127.0.0.1 --port 8765

# 3. 另一个终端解析项目
curl -X POST http://127.0.0.1:8765/api/parse \
  -H 'Content-Type: application/json' \
  -d '{"root": "/absolute/path/to/your/project"}'

# 4. 结构化查询
curl -X POST http://127.0.0.1:8765/api/query \
  -H 'Content-Type: application/json' \
  -d '{"field": "dependencies", "op": "contains", "value": "helper"}'
```

解析时加 `"persist": true` 可直接落盘；`query` / `check-drift` 会优先从 `.ailang/` 加载，服务重启后语义层仍在。

| `.ailang/` 下文件 | 作用 |
|---|---|
| `semantic-layer.json` | 机器可读的唯一权威源，可 diff、可校验 |
| `semantic-layer.md` | 自动生成的审阅视图，下次同步会覆盖，勿手改 |

完整端点见 `/openapi.json`：`/health`、`/api/parse`、`/api/query`、`/api/check-drift`、`/api/budget`、`/api/schema`、`/api/symbols`、`/api/effect-rules`、`/api/effect-rules/match`、`/api/drift-report`、`/api/ledger`，以及遥测 `/api/telemetry/status|export|clear`。

## 四种入口

所有入口调用同一个 `ailang-server` 内核，没有独立业务逻辑。

| 入口 | 启动方式 | 说明 |
|---|---|---|
| HTTP API + Web UI | `ailang-server --ui` → `http://127.0.0.1:8765/gui/` | 查看函数、依赖、effect 与漂移面板 |
| 编码助手 CLI | `python skills/ailang/scripts/ailang.py parse <path>` | 仅用标准库，需内核运行 |
| 编辑器 LSP | `ailang-lsp --root <path>` | stdio JSON-RPC，hover 显示语义骨架 |
| MCP stdio | `ailang-mcp` | JSON-RPC 2.0，`parse`/`query`/`schema`/`budget` 四个工具 |

```bash
export AILANG_KERNEL_URL=http://127.0.0.1:8765
python skills/ailang/scripts/ailang.py query --field effects --op contains --value network
```

本地运行不需要任何服务或 API key：

```bash
python examples/end_to_end.py
```

## 库用法示例

```python
from ailang.contracts import Contract, ContractVerifier

contract = Contract("add", postconditions=[lambda r, a, b: r == a + b])
result = ContractVerifier().repair(
    lambda a, b: a - b,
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
assert result.trusted is False  # 严格模式拒绝仅假定的义务
assert result.diagnostics[0].code.value == "CONTRACT_UNTRUSTED"
```

## 模块清单

<details>
<summary>核心</summary>

| 模块 | 职责 |
|---|---|
| `diagnostics.py` | 结构化 JSON 诊断、严重度过滤、修复提示 |
| `contracts.py` | 函数级契约验证与自动修复闭环 |
| `trust.py` | 义务三态、空洞契约告警、交叉验证 |
| `effects.py` | 副作用标注、访问控制、并行冲突分析 |
| `constraints.py` | 校验生成的语义层输出（不约束宿主代码） |
| `adapter.py` / `multilang.py` | Python AST 与 tree-sitter 解析器 |

</details>

<details>
<summary>索引、漂移与接口</summary>

| 模块 | 职责 |
|---|---|
| `consistency.py` | 逐文件源码指纹对账，定位过期条目 |
| `query.py` | 按依赖/effect 结构化查询 |
| `budget.py` | token 预算内函数排名，附可解释理由 |
| `schema.py` | 固定 XML 分区（minimal/standard/full），骨架优先、按需展开 |
| `ledger.py` | 义务账本对账、两级空洞、契约放宽检测 |
| `symbols.py` | 跨语言稳定 symbol ID，区分重命名/移动/漂移 |
| `drift_report.py` | 漂移 Report/Test Suite/时间线 + SARIF 子集 |
| `effect_rules.py` | 外置 YAML effect 规则，纯标准库解析 |
| `uncertainty.py` | 置信度与审核队列 |
| `taskview.py` | 按标签切片语义 |
| `tokenopt.py` | 紧凑编码与美化渲染 |
| `crosslang.py` | 跨语言统一语义 IR |
| `history.py` | 决策版本历史 |
| `server.py` / `webui.py` / `lsp.py` / `mcp_server.py` | 统一内核与入口适配 |

</details>

## 实验证据

报告在 [`experiments/results/`](experiments/results/)。同一批任务跑三组题面：

| 组 | 内容 |
|---|---|
| A | 裸源码片段 |
| B2 | 源码 + 裸函数名清单（约 200 token） |
| B | 源码 + 完整 ailang 语义层 |

| 场景 | 结果 | 关键数字 |
|---|---|---|
| 探索 / 盲定位 | 初步正向 | A 0% → B2 55–80% → B/BC ~100%；反泄漏后净胜普通 API 文档 +6(ds)/+3(glm) |
| 多轮探索速度 | 有正有负 | 平均轮次 3.4→2.4（−29%），但全量语义层语境开销 +46%（2424→3530）；预算 minimal + 按需展开把首轮语境从 909 降到 465 token（−49%） |
| 漂移检测 | 可靠 | 8/8 检出（含自报更新成功的静默腐化） |
| 代码审查 / 缺失型缺陷 | 无增量甚至略负 | realbugs 裸清单 ≥ 完整层；multibugs glm-5-3-flash B 62% < A 75% |

**局限**：样本小（多为 5–15 题）、单一自建样本项目、部分模型额度中断。历史 FAIL 率是字符级词表判定，LLM 复判发现 238 条 FAIL 中 38.7% 是词表误判；同权重端点重测尚未完成。测试全绿只说明模块行为符合预期，不等于语义层能让结果更准更快。

## 参与贡献

见 [CONTRIBUTING.md](CONTRIBUTING.md) 和众包 A/B 指南 [docs/community-ab.md](docs/community-ab.md)。正负结果都欢迎。

## 遥测（可选，默认关闭）

- 不开启就完全不记录、不联网；开启方式：`AILANG_TELEMETRY=1`，或在 `~/.ailang/telemetry.json` 写 `{"enabled": true}`。
- 只写本地 `~/.ailang/telemetry.jsonl`，软件从不上传。
- 字段：事件名、耗时、成功/失败、错误码类别、模型名、token 数。不收集源码、文件路径、题干、答案、API key 或环境变量。

```bash
curl http://127.0.0.1:8765/api/telemetry/status
curl http://127.0.0.1:8765/api/telemetry/export
curl -X DELETE http://127.0.0.1:8765/api/telemetry/clear
python experiments/export_telemetry.py -o my-metrics.json
```

## 开发

```bash
.venv/bin/python -m pytest tests/ -q               # 504 tests
.venv/bin/python -m pytest tests/ -q --cov=ailang  # 18 模块
```

## 许可证

**MITNC-1.0**（"MIT + No Claude"），source-available：除 Anthropic, PBC 及其关联方外，其余主体享有 MIT 基础上的宽松许可；被排除方不得使用、复制、训练、微调、蒸馏或评估本项目。非 OSI 认证，包含欧盟 DSM 指令第 4(3) 条下的机器可读 TDM 选择退出声明。详见 [LICENSE](LICENSE)。

## 设计文档

[docs/superpowers/specs/2026-12-19-ai-language-design.md](docs/superpowers/specs/2026-12-19-ai-language-design.md)。
