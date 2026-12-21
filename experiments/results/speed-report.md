# 「快」维度：多轮 agent 探索实验（2026-12-20；2026-12-22 预算纪律复测）

## 一、动机

此前所有实验只测「准」，未测「快」。语义层主张「让 agent 更快定位」，本实验用
多轮协议验证：模型每轮输出一个 JSON 动作（query 源码 / deps 依赖 / answer 最终答案），
runner 按动作返回信息，直到 answer 或撞轮次上限（6 轮）。

**token +46% 根因**（2026-12-22 定位）：旧 BC 组把全量 `render_compact` 语义层
（含 calls 依赖边 / 契约 / 视图 / 描述）在首轮一次性注入（≈801 est token），
并在多轮历史回传中反复累计；实验测得平均 3530 token vs B2 的 2424（+46%）。
内核早已提供 `/api/budget` 与 `/api/schema`（三级 inclusion + hydrate），但 skill
脚本与 SKILL.md 未暴露，实验侧也未使用——这是 token 开销的真正来源。

## 二、设计

- 题目：explore_tasks 前 5 题（E1–E5），judge 复用 judge_explore（字符级）。
- 组别：
  - **A**（无上下文）
  - **B2**（裸符号清单，仅 150 est token）
  - **BC**（旧全量反泄漏语义层 `render_compact(clean_descriptions=True)`，≈807 est token）
  - **BC2**（新增：默认 minimal + 预算 top-N + 按需 hydrate，见下）
- 源码索引：真实 `phone_ai.py`（812 行）+ `ai_judgment_cache.py`，44 个符号，只读。
  旧路径在脱敏后失效，现自动探测 `/mnt/c/gotmp/tg-search/app/services/phone_ai.py`，
  可用 `AILANG_SPEED_SOURCE` 覆盖；无源码时回退到内联片段索引（保证可复现）。
- 模型：glm-5-4-261123（temperature=0，thinking 关；ds 曾因限额停用）。

## 三、2026-12-22 预算纪律改造（BC2 组）

BC2 使用 `experiments/semantic_layer.py::render_budget_nav(budget=400)`：
- 复用内核同一套 `budget.select_within_budget` 语义排名，只给预算内 ranked 的
  minimal 导航（name|params|effects），**不内联** calls / 契约 / 视图 / 描述；
- 依赖边通过 `deps` 动作按需 hydrate（协议等价于 skill 的 `schema --hydrate`）；
- 全部 32 个符号仍在预算内（≈354 est token，旧 BC 的 44%），无漏符号；
- 首轮注入语境（system + 导航图 + 题目）确定性估算 **465 tokens**（B2 258 / BC 909），
  远低于 2500 目标；该量是「预算纪律」直接约束的确定性指标。

对应 skill 侧纪律（`skills/ailang/SKILL.md` + `scripts/ailang.py`）：
默认 minimal → `budget` 取 top-N → 仅需要时 `schema --hydrate <fn>`；
大项目绝不无裁剪跑 `schema context`（1035 函数 even minimal ≈674KB/190k token）。

## 四、结果

### 4.1 确定性指标（可离线验证，≤2500 目标）

| 组 | 首轮语境 est token | 是否 ≤2500 |
|---|---|---|
| B2 | 258 | ✅ |
| BC（旧全量） | 909 | ✅ |
| BC2（预算 minimal） | 465 | ✅ |

语境侧 +46% 根因已消除：BC2 首轮语境比旧全量 BC **少 49%**（465 vs 909）。

### 4.2 真实模型复测（glm-5-4，2026-12-22，**被 429 中断**）

运行 8/15 次后账号触发 429（模型服务因「安全体验模式」暂停，需用户在火山方舟
控制台调整限额/关闭该模式后重跑）。已完成记录见
`20261221T172655Z-speed-budget-glm-partial.json`：

| 题 | 组 | 成功 | 轮次 | 首轮语境≈ | 总 token |
|---|---|---|---|---|---|
| E1 | B2 | ✅ | 3 | 258 | 1983 |
| E1 | BC | ❌ | 3 | 909 | 4588 |
| E1 | BC2 | ✅ | 3 | 465 | 2770 |
| E2 | B2 | ✅ | 3 | 258 | 2290 |
| E2 | BC | ✅ | 4 | 909 | 8182 |
| E2 | BC2 | ✅ | 4 | 465 | 5717 |
| E3 | B2 | ✅ | 5 | 258 | 5809 |
| E3 | BC | ✅ | 3 | 909 | 4168 |

逐题对照：**BC2 在 E1 用 2770 token 答对，旧 BC 用 4588 token 答错**；E2 两组都答对，
BC2 省 2465 token（−30%）。方向一致：预算导航在保持/提升成功率的同时降低总 token。

### 4.3 诚实边界

- **不能声称「平均总 token ≤2500」**：6 轮上限下总 token 由模型探索轮数决定
  （E2 花 4 轮即 >5000），预算纪律约束的是**注入语境**（已 ≤2500），不是模型行为。
- 本轮真实复测被 429 中断、样本仅 8 次，均值不具统计显著性；方向信号可信，幅度待完整重跑。
- 历史全量 5 题结果（旧源码索引）：A 0/5、B2 5/5（2424）、BC 5/5（3530，+46%）。
  本轮换了更长真实源码片段，绝对 token 不可与历史直接比，组间对照才有意义。

## 五、产物

- `experiments/semantic_layer.py`：`render_budget_nav()`（预算 top-N 的 minimal 导航）
- `experiments/run_speed.py`：BC2 组 / 源码路径自动探测 / `context_tokens` 确定性指标 /
  异常时部分结果落盘 / `--groups` 可选 BC2
- `tests/test_speed.py`：10 单测（预算 ≤2500、反泄漏、source index 可用、组间大小关系）
- 结果：`20261221T172655Z-speed-budget-glm-partial.json`（glm，429 中断于 8/15）
- 待办：用户调整火山方舟限额后，用 `--groups B2,BC,BC2 --tasks 5` 完整重跑并回填 4.2。
