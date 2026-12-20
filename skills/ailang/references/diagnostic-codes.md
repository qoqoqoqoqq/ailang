# ailang 诊断码与修复动作

来源：`src/ailang/diagnostics.py::DiagnosticCode`（稳定机器可读错误码）。

## 严重度

| severity | 含义 | agent 动作 |
|---|---|---|
| `error` | 必须修复 | 按对应诊断码产出修复；ERROR 且无 fixes 时 `needs_fix=True` |
| `warning` | 供人审核 | 标出供人确认，不擅自改（尤其"仅假定"义务） |
| `info` | 提示 | 一般忽略 |

## 诊断码

| code | 触发 | 修复动作 |
|---|---|---|
| `SYNTAX_ERROR` | 语义层语法错误 | 按 `fixes[].description` 修语法；勿猜语义 |
| `TYPE_ERROR` | 类型不匹配 | 对照函数签名修类型 |
| `CONTRACT_VIOLATION` | 前置/后置/不变量失败 | 看反例参数，判断是契约过严还是实现错误；**勿直接放宽契约**（防作弊） |
| `CONTRACT_UNTRUSTED` | 严格模式下存在"仅假定"义务或未交叉验证 | 补交叉验证证据，把 ASSUMED 升级为 PROVED/RUNTIME_CHECK，或降级为宽松模式并交人审核 |
| `CONTRACT_WEAKENED` | 修复契约时义务被降级或删除（与 `before` 对比），契约被放宽的反作弊信号 | **不要当成修好了**：恢复被降级/删除的义务，或补上真实验证证据；放宽契约蒙混过关无效 |
| `VACUOUS_CONTRACT` | 空洞契约（恒真/无信息量） | 补真实约束；不要为了满足检查写 `lambda: True` |
| `EFFECT_VIOLATION` | effect 越权（如未声明网络访问） | 在语义层补 effect 标注，或调整访问控制策略 |
| `CONSISTENCY_DRIFT` | 语义层与源码哈希不一致 | 重新从当前源码生成语义层。**注意**：这是粗粒度信号，不指出漂移类型，也不区分无关的正常演化——需人工判断 |
| `QUERY_ERROR` | 结构化查询字段/算子非法 | 检查 field ∈ {function_name,dependencies,effects}、op ∈ {equals,contains} |

## 义务三态（trust.py）

| 状态 | 含义 |
|---|---|
| `PROVED` | 已证明（交叉验证通过） |
| `RUNTIME_CHECK` | 运行时检查（可带不确定性） |
| `ASSUMED` | 仅假定（严格模式拒绝，宽松模式 WARNING） |

## 反自欺提示

- 字符级命中诊断码 ≠ 真正修复。例如 `CONSISTENCY_DRIFT` 只说"漂移了"，不说是契约过时、依赖缺失还是符号重命名。
- 修复后必须重新验证（换源码哈希重跑 check-drift），不要只看"我改了"。
