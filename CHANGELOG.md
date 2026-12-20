# 更新日志（Changelog）

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [SemVer](https://semver.org/lang/zh-CN/)。

## [0.1.0] - 2026-12-20

第一版实验版。许可协议：MITNC-1.0（"MIT + No Claude"，source-available，非 OSI）。

### 三入口（共享统一 HTTP 内核 `ailang-server`）
- 本地 Web 应用：NiceGUI 挂载 FastAPI（`ailang-server --ui` → `/gui`），函数/依赖/effect 查看与漂移可视化
- Agent Skill 包：标准 SKILL.md（agentskills 规范）+ stdlib 脚本，8 个子命令
- 编辑器接口：pygls LSP 薄适配层（`ailang-lsp`）+ HTTP/OpenAPI
- MCP 工具层：`ailang-mcp` 薄 stdio JSON-RPC 2.0，四工具只读注解

### 18 个功能模块
- P0 MVP：诊断流、契约验证与自动修复、契约可信（义务三态/空洞报警）、effect 标注、约束解码（仅语义层）
- 补强：不确定性量化、一致性守护（逐文件哈希账本对账）、结构化查询、任务视图、token 优化、跨语言 IR、语义演化历史
- P1 级：契约账本（三态对账+反作弊）、稳定 symbol ID、漂移报告（SARIF 子集）、effect 规则外置（YAML）、skeleton+按需 hydrate

### 核心能力
- 外挂式语义层：`ailang-init` 在现有项目生成 `.ailang/`（JSON 权威源 + MD 人审视图），不修改宿主源码
- 多宿主语言：Python（AST）、TypeScript/TSX、Rust、Go、C（tree-sitter，可选依赖）
- 统一内核 11 个 API 端点（parse/query/check-drift/budget/schema/symbols/effect-rules/drift-report/ledger…）
- 可选匿名遥测（默认关闭、仅本地存储、绝不联网上传）
- 众包 A/B 验证工具链（三组对照：裸源码 / 裸符号清单 / 完整语义层）
- 490 个 pytest 测试全部通过

### 已知局限（诚实声明）
- 核心假设（语义层让 agent 更快/更准）尚未在真实长期演化代码库上完整验证；隔离实验显示收益主要来自导航效应
- 样本量小、单一自建样本项目；语义契约的 LLM 补全（`ContractEnricher`）留了扩展点未实现

[0.1.0]: https://github.com/REPLACE_WITH_OWNER/ailang/releases/tag/v0.1.0
