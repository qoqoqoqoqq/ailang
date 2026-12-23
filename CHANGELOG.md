# 更新日志

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [SemVer](https://semver.org/lang/zh-CN/)。

## [0.1.0] - 2026-12-20

第一版实验版。许可协议：MITNC-1.0（"MIT + No Claude"，source-available，非 OSI）。

### 新增
- 外挂式语义层：`ailang-init` 在现有项目生成 `.ailang/`（`semantic-layer.json` 权威源 + `semantic-layer.md` 审阅视图），不修改宿主源码；解析结果可持久化，服务重启后仍可查询
- 多语言解析：Python（标准库 `ast`）、TypeScript/TSX、Rust、Go、C（tree-sitter，可选依赖）
- 统一 HTTP 内核（`ailang-server`），端点包括 `parse` / `query` / `check-drift` / `budget` / `schema` / `symbols` / `effect-rules` / `drift-report` / `ledger` 等
- 四个入口：本地 Web UI（`--ui`）、编码助手 CLI（`skills/ailang/scripts/ailang.py`）、编辑器 LSP（`ailang-lsp`）、MCP stdio（`ailang-mcp`）
- 契约可信机制：义务三态、空洞契约告警、契约放宽检测；逐文件哈希漂移对账；稳定 symbol ID；外置 YAML effect 规则；skeleton + 按需 hydrate；token 预算视图
- 可选匿名遥测（默认关闭、仅本地存储、不联网上传）
- 众包 A/B 验证工具链（三组对照：裸源码 / 裸符号清单 / 完整语义层）
- 504 个 pytest 测试全部通过

### 已知局限
- 核心假设（语义层让编码助手更快或更准）尚未在真实长期演化代码库上完整验证；隔离实验显示收益主要来自导航效应
- 样本量小、单一自建样本项目；语义契约的自动补全（`ContractEnricher`）留了扩展点未实现

[0.1.0]: https://github.com/qoqoqoqoqq/ailang/releases/tag/v0.1.0
