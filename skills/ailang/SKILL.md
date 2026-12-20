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

## 反自欺清单（必须遵守）

- 语义层是**草案（draft）**：只含源码可客观推导的骨架，不臆测行为结论；契约/effect 的语义补全要另行验证。
- 字符级匹配不等于正确：诊断码 `CONSISTENCY_DRIFT` 指出「哪里漂移」，但**不指出漂移类型**，也不能区分无关的正常演化——需要人工判断。
- pytest 全绿、解析成功 ≠ 语义层对 AI 真的有用；这是待验证假设，见项目 README「实验证据」。

## 资源

- `scripts/ailang.py`：调用内核的命令行封装（stdlib urllib，无额外依赖）
- `references/diagnostic-codes.md`：诊断码、严重度、对应修复动作
- `references/api-contract.md`：HTTP 端点与请求/响应格式
