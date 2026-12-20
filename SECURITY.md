# 安全策略（SECURITY）

## 报告漏洞

请**不要**在公开 Issue 中报告可被利用的安全漏洞。

当前阶段（实验版）暂无私密安全邮箱，请按以下方式报告：

1. 在 GitHub 上新建一个 Security Advisory（仓库 Security → Advisories → New draft security advisory）；如你的账号无法使用该功能，可先开一个标题为 `[security] <一句话描述>` 的空 Issue，**不要**写复现细节，维护者会私信对接。

预期响应：48 小时内确认，7 天内给出初步评估。修复发布后会在 CHANGELOG 中致谢报告者（除非要求匿名）。

## 范围

- `ailang-server` / `ailang-lsp` / `ailang-mcp`：设计为**本地**运行（默认监听 127.0.0.1）。任何能被本地非授权进程访问、或在监听非回环地址时造成代码执行/越权读文件的路径，都在范围内。
- `.ailang/semantic-layer.json`：AI 可增量更新的语义层文件。**该文件是数据不是代码**，但若其内容会被拼接执行（如路径穿越到宿主文件系统），属于安全问题。
- 遥测：`telemetry.py` 的隐私底线是绝不收集源码/路径/题干/答案/key。任何字段越界都请报告。

## 不在范围内

- 宿主项目自身的漏洞（ailang 只读宿主源码）
- 依赖的实验脚本（`experiments/`）因自带 API key 导致的泄露——key 归使用者管理
