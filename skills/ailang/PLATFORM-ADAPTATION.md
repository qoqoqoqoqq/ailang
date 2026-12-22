# 平台适配说明（PLATFORM-ADAPTATION）

> **本技能是 DSH 中文平台适配版**（locale: zh-CN-platform-adapted），2026-12-22 起为唯一版本——不再维护独立的英文开源发布版。

## 语言策略（2026-12-22 用户拍板）

平台用户提示词为中文，技能全面适配中文：

| 部分 | 语言 | 理由 |
|---|---|---|
| SKILL.md 正文指令 | 简体中文 | 中文正文提升中文模型的指令遵循度，省去「中文理解→英文指令→执行」的翻译损耗 |
| frontmatter 规范字段（name/license/compatibility） | 英文 | 机器读的规范字段，英文是标准，不翻译 |
| description 触发词 | 中英双语 | 路由信号须覆盖中英两种用户原话；v2 全英文时中文 prompt 实测 0 触发，删任一侧都会 undertrigger |
| 命令 / 代码 / API 路径 / 诊断码 | 英文原样 | 与内核行为一一对应，翻译会引入漂移 |
| `references/*.md`（API 契约、诊断码） | 英文 | 契约层保持与内核一一对应 |
| `scripts/ailang.py` | 英文 | 执行层代码不翻译 |

## 已验证的依据

- description v2 全英文：中文 prompt 0 触发（实测）；v3 起补中文触发短语后盲测 29/29。
- 正文中文化后中文指令遵循度提升（DSH 平台实际运行验证）。

## 维护规则

1. **仓库 `C:\wwwroot\skills\ailang` 是唯一事实源**，git 跟踪；本目录（DSH 插件运行时）与之逐字节同步（scripts/references/evals 哈希一致，SKILL.md 逐字一致）。
2. **description 任何变更必须重跑盲测**（29-prompt 去标识盲测，正例 100%、反例 0 误触发，见 `evals/history.json`）；禁止未盲测删触发短语（v5 曾删词导致「继续推进开发」类 prompt 回退）。
3. 内核端点变更时先改 `references/api-contract.md`（英文），再同步 SKILL.md 中文正文中的相应表述。
