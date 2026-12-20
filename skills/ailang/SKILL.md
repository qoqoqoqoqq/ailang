---
name: ailang
description: 解析、查询与诊断代码库的外挂式语义层（effect、依赖、契约三态、漂移检测）。当 agent 需要快速理解一个陌生 Python/TS/Rust/Go/C 项目的函数结构、调用依赖、副作用，或需要检查语义层是否随代码演化而腐烂时，加载本技能。也用于把 ailang 的诊断码转成可执行的修复建议。
---

# ailang 语义层技能

以 AI 为第一读者：用结构化语义（而非裸读源码）快速定位与理解代码。

## 何时使用

- 接手陌生代码库，需要函数/依赖/effect 的结构化地图
- 需要按依赖或副作用查询「谁调用了 X」「哪些函数有网络副作用」
- 需要检查 AI 维护的语义层是否落后于源码（漂移）
- 需要把 ailang 的结构化诊断转成修复动作
- 对比两版符号，判断哪些是重命名 / 移动 / 漂移 / 新增 / 删除（用 `symbols`）
- 查看外置 effect 规则，或按调用名推断 effect 类别（用 `effect-rules`）
- 要漂移时间线 / SARIF 报告 / 可复现断言（用 `drift-report`，比 `check-drift` 更完整）
- 契约改动后做可信对账，防止「修复」其实是放宽契约蒙混过关（用 `ledger`）

## 前置条件

ailang 内核需在运行（默认 `http://127.0.0.1:8765`）：
```bash
ailang-server --host 127.0.0.1 --port 8765
```
可通过环境变量 `AILANG_KERNEL_URL` 覆盖内核地址。

## 工作流

1. **解析项目**（一次性）：
   ```bash
   python scripts/ailang.py parse /absolute/path/to/project
   ```
   得到函数列表（含参数、依赖边、effect 线索）。多语言项目自动按扩展名分派。

2. **结构化查询**（避免 grep 式盲搜）：
   ```bash
   python scripts/ailang.py query --field dependencies --op contains --value helper
   python scripts/ailang.py query --field effects --op contains --value network
   ```
   支持 `field = function_name | dependencies | effects`，`op = equals | contains`。

3. **漂移检测**（语义层是否腐烂）：
   ```bash
   python scripts/ailang.py check-drift --snapshot snapshot.json
   ```
   快照格式见 `references/diagnostic-codes.md`。

4. **根据诊断修复**：读取 `references/diagnostic-codes.md`，按诊断码采取对应动作。

5. **符号变化分类**：对比两版符号（数组或 `{id: fingerprint_tokens}`）：
   ```bash
   python scripts/ailang.py symbols --before @before.json --after @after.json
   ```
   返回 `renamed / moved / drifted / added / removed` 五类。集合里带指纹 token 时
   才能识别重命名与漂移；纯 `list[id]` 只能识别移动 / 新增 / 删除。

6. **Effect 规则**：查看外置规则（`rules/effects.yaml`），或按调用名匹配：
   ```bash
   python scripts/ailang.py effect-rules
   python scripts/ailang.py effect-rules --match requests.get
   ```
   返回 `{call_name, effects}`；口径与 parse 阶段的 effect 推断一致。

7. **漂移报告**：生成报告 + 断言 + 时间线 + SARIF（比 `check-drift` 多时间线与 SARIF）：
   ```bash
   python scripts/ailang.py drift-report --snapshots @snapshots.json \
       --observed-source-hash <sha256> --max-drifts 0
   ```
   `--snapshots` 为快照 list；`--per-file-observed` 可传逐文件当前哈希做精确对账；
   默认有任何漂移即失败，`--no-fail-on-any-drift` 可关闭。
   返回 `{report, suite, timeline_markdown, sarif}`。

8. **契约可信对账**：检查义务三态与空洞，并在提供 `before` 时检测契约是否被放宽：
   ```bash
   python scripts/ailang.py ledger --contract @contract.json \
       --verifier-environments @envs.json --before @before.json
   ```
   `contract` 形如 `{"function": "f", "obligations": [{"name": "post", "state": "proved"}]}`；
   `state` ∈ `proved|runtime_check|assumed`，`verifier_environments` 里 `null` 表示 skipped。
   默认严格模式，`--no-strict` 关闭。返回 `{ledger, diagnostics}`。

## 反自欺清单（必须遵守）

- 语义层是**草案（draft）**：只含源码可客观推导的骨架，不臆测行为结论；契约/effect 的语义补全要另行验证。
- 字符级匹配不等于正确：诊断码 `CONSISTENCY_DRIFT` 指出「哪里漂移」，但**不指出漂移类型**，也不能区分无关的正常演化——需要人工判断。
- 契约修复若触发 `CONTRACT_WEAKENED`（义务被降级或删除），这是反作弊信号，**不要当成修好了**，必须恢复原义务或补真实验证。
- pytest 全绿、解析成功 ≠ 语义层对 AI 真的有用；这是待验证假设，见项目 README「实验证据」。

## 资源

- `scripts/ailang.py`：调用内核的命令行封装（stdlib urllib，无额外依赖）
- `references/diagnostic-codes.md`：诊断码、严重度、对应修复动作
- `references/api-contract.md`：HTTP 端点与请求/响应格式
