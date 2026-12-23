# ailang

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](LICENSE)
[![CI](https://github.com/qoqoqoqoqq/ailang/actions/workflows/ci.yml/badge.svg)](https://github.com/qoqoqoqoqq/ailang/actions/workflows/ci.yml)

[English](README.md) | **简体中文**

ailang 给现有代码库外挂一层结构化语义索引：函数签名、调用依赖、副作用、契约和漂移检查。它不修改你的源码，也不要求你迁移到新语言或新工具链——代码始终是唯一真相源，ailang 只是坐在旁边。

语义层写在 `.ailang/` 目录里，是纯 JSON 加一份自动生成的 Markdown 视图，可以像普通文件一样 diff、审阅、纳入版本控制。

## 它提供什么

指定项目根目录，ailang 在函数级解析源码：

- **骨架**：模块、类、函数签名，带文件和行号。
- **依赖**：谁调用了谁、谁引用了谁。
- **副作用**：显式声明的 effect（网络、文件系统、数据库等），规则来自 `rules/effects.yaml`。
- **契约**：前置/后置条件与不变量，义务三态校验（`proved` / `runtime-checked` / `assumed`），空洞契约和契约被削弱时告警。
- **漂移检查**：逐文件源码哈希与记录对账，过期条目直接定位，不用猜。

磁盘格式刻意保持朴素：文件里是 JSON，传输走 HTTP JSON 或 stdio JSON-RPC。没有要学的新语言，也没有要换掉的编译器。

## 支持语言

| 语言 | 解析器 | 额外安装 |
|---|---|---|
| Python | 标准库 `ast` | 无 |
| TypeScript / TSX、Rust、Go、C | tree-sitter | `pip install -e '.[multilang]'` |

## 安装

要求 Python ≥ 3.11。

```bash
pip install -e .                  # 核心库 + HTTP 服务
pip install -e '.[multilang]'     # TS/Rust/Go/C 解析
pip install -e '.[webui]'         # 本地 Web UI
pip install -e '.[lsp]'           # 编辑器 LSP
pip install -e '.[all]'           # 全部
```

## 快速开始

```bash
# 1. 在项目里生成 .ailang/（不动源码）
cd /path/to/your/project
ailang-init .

# 2. 启动服务
ailang-server --host 127.0.0.1 --port 8765

# 3. 另一个终端解析项目
curl -X POST http://127.0.0.1:8765/api/parse \
  -H 'Content-Type: application/json' \
  -d '{"root": "/absolute/path/to/your/project"}'

# 4. 查询语义层
curl -X POST http://127.0.0.1:8765/api/query \
  -H 'Content-Type: application/json' \
  -d '{"field": "dependencies", "op": "contains", "value": "helper"}'
```

给 `/api/parse` 传 `"persist": true` 即可落盘。`query` 和 `check-drift` 会优先读 `.ailang/`，服务重启后语义层还在。

| `.ailang/` 下的文件 | 作用 |
|---|---|
| `semantic-layer.json` | 机器可读的权威源，可 diff |
| `semantic-layer.md` | 自动生成的审阅视图，同步时会重新生成，勿手改 |

服务启动后，完整端点列表在 `/openapi.json`：`/api/parse`、`/api/query`、`/api/check-drift`、`/api/budget`、`/api/schema`、`/api/symbols`、`/api/effect-rules`、`/api/drift-report`、`/api/ledger`，以及 `/api/telemetry/status|export|clear`。

## 配合编码助手使用

所有入口都跑在同一个 `ailang-server` 内核上，按你的环境选一个：

| 入口 | 命令 | 说明 |
|---|---|---|
| HTTP API + Web UI | `ailang-server --ui` → `http://127.0.0.1:8765/gui/` | 浏览器里看函数、依赖、副作用、漂移 |
| Agent skill / CLI | `python skills/ailang/scripts/ailang.py parse <path>` | 面向编码助手的纯标准库封装 |
| 编辑器 LSP | `ailang-lsp --root <path>` | stdio JSON-RPC，悬停显示语义骨架 |
| MCP 服务 | `ailang-mcp` | stdio JSON-RPC 2.0，工具：`parse`、`query`、`schema`、`budget` |

```bash
export AILANG_KERNEL_URL=http://127.0.0.1:8765
python skills/ailang/scripts/ailang.py query --field effects --op contains --value network
```

本地跑不需要任何 API key，也不依赖外部服务：

```bash
python examples/end_to_end.py
```

上下文吃紧的场景，`/api/budget` 在 token 预算内给函数排序，`/api/schema` 返回骨架并支持按函数名展开——先拿地图，需要哪块细节再展开哪块。

`skills/ailang` 下的技能是为 **DeepSeek Harness** 平台调校的：触发描述、截断行为、原生工具对接都按该平台的规则来。换其他 AI 平台需要自己适配——[适配指南](docs/platform-adaptation.md)列出了要重做的部分、中英文实测结论和移植步骤。

## 实验实际测到了什么

报告在 [`experiments/results/`](experiments/results/)。每轮在同一批任务上对比三种题面：

| 组 | 题面 |
|---|---|
| A | 裸源码片段 |
| B2 | 源码 + 函数名清单（约 200 token） |
| B | 源码 + 完整 ailang 语义层 |

| 场景 | 结果 |
|---|---|
| 盲定位 | A 0% → B2 55–80% → B ~100%；反泄漏对照后，比纯 API 文档高 +6（ds）/ +3（glm） |
| 多轮探索 | 轮次 3.4 → 2.4（−29%）；全量语义层上下文多耗 46%，预算裁剪 + 按需展开把首轮上下文从 909 降到 465 token（−49%） |
| 漂移检测 | 8/8 检出，包括一次更新方声称成功、实际已静默腐烂的情况 |
| 缺陷审查 | 无收益、甚至略负——裸符号清单与全量层持平；多 bug 任务上 B 62% 低于 A 的 75% |

这些是在自建小项目上的小样本实验，坦率的总结是：**测到的收益主要来自导航效应——一份函数名索引——而不是语义标注本身。** 完整语义层在名字清单之外还有没有增量，仍是一个开放问题。这正是[众包 A/B 协议](docs/community-ab.md)存在的理由：用你自己的代码库和模型跑同一套三组对照，测到什么就报什么。

## 参与贡献

见 [CONTRIBUTING.md](CONTRIBUTING.md)。[docs/community-ab.md](docs/community-ab.md) 说明如何提交一轮实验：三组固定题面、你自己的模型、本地判定。负结果和正结果同样有用。

## 许可证

**MITNC-1.0**（"MIT + No Claude"），source-available 许可：除 Anthropic, PBC 及其关联方外，其余主体享有 MIT 基础上的宽松权利；被排除方不得使用、复制、训练、微调、蒸馏或评估本项目。非 OSI 认证。全文见 [LICENSE](LICENSE)。

## 设计背景

当初为什么选「旁挂语义层」而不是编译器、现在这套架构从哪来，记录在 [docs/superpowers/specs/2026-12-19-ai-language-design.md](docs/superpowers/specs/2026-12-19-ai-language-design.md)（中文）。
