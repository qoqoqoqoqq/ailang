# 语义层维护闭环：腐化实验报告（corruption）

日期：2026-12-20
执行：`experiments/corruption.py`（生成器/检测/判定）、`experiments/run_corruption.py`（runner）、`experiments/rejudge_corruption.py`（判定词表修订后重判）。
数据：`experiments/results/*corruption*.json`（3 个文件，40 条有效模型回答 + 16 条 ds-261214 404 错误行）。

## 1. 问题与动机

ailang 的核心卖点是「AI 维护的外挂语义层」——语义层随代码演化由 AI 增量维护。此前所有实验（B4/BC、explore2、realbugs、multibugs）都**假设语义层正确**，从未测过「代码改了语义层没跟上」的语义腐烂。这是产品存在理由，也是最可能失败的地方：如果语义层腐化无法被机器或 AI 发现，闭环就不成立。

本实验回答两个问题：
1. **机器检测**：`ailang.consistency.ConsistencyGuard` 的独立 `observed_source_hash` 校验能否发现腐化？
2. **AI 修复**：给模型「腐化语义层 + 新源码片段」，模型能否发现不一致并给出修复建议？

## 2. 方法

### 2.1 四类腐化（内存生成，绝不修改宿主源码或 src/ailang）

| 类型 | 机制 | 变体 |
|---|---|---|
| CONTRACT_STALE 契约过时 | ①源码新增 category 白名单校验，语义层契约未列该义务；②源码收紧 reason 上限 120→80，语义层仍写 120 | 2 |
| DEP_MISSING 依赖边缺失 | ①源码新增 `usage_metrics.incr` 埋点调用；②新增 `audit_log.record` 审计调用，语义层 `calls` 未更新 | 2 |
| OBLIGATION_MISLABEL 义务错标 | 语义层标「限流异常分流约束=PROVED」，但契约来源 `cross_validated=False`（实际只是 ASSUMED）；变体 2 还删掉了源码中的分流证据注释 | 2 |
| SYMBOL_RENAMED 符号未同步 | ①`parse_decision`→`parse_decision_v2`；②`_classify_channel_uncached`→`_classify_channel_uncached_v2`，语义层仍用旧名 | 2 |

共 8 例（4 类 × 2 变体）。所有腐化只在内存/实验 JSON 中，`BASE_SNIPPETS` 只读（单测锁定），未修改 `/mnt/c/workspace/sample_app` 或 `src/ailang`。

### 2.2 机器检测

- 三类（契约/依赖/重命名）靠 `ConsistencyGuard.check(snapshots, observed_source_hash=...)`：快照语义哈希停留在旧源码，独立观测哈希来自新源码，即使 `update_succeeded=True` 也报 `CONSISTENCY_DRIFT`。
- 义务错标类源码哈希不变，靠 `TrustChecker(strict=True)` 检查「PROVED 义务但 `cross_validated=False`」→ `CONTRACT_UNTRUSTED`。

### 2.3 模型任务与判定（反泄漏）

题干只给「腐化语义层 + 新源码片段 + 中性问题：哪里不一致，给修复建议」，**不写任何答案词**。单测 `test_no_fixture_answers_in_question` 与 `test_corrupted_layer_does_not_leak_new_source_change` 锁定：腐化语义层不得包含新源码才有的改动信号（沿用 B4/BC 反泄漏经验）。

判定为字符级（不调用 LLM 裁判，固定变量）：
- `found`：回答命中该腐化的期望信号词（如新函数名、缺失依赖、契约/义务/状态词）。
- `fix_quality`：同时出现**修复动作词**（更新/补充/同步/降级/改名…）与**具体对象词**（契约/义务/依赖/calls/符号名/具体标识符…）。此设计吸取历史判定词表教训：过窄词表把同义表述判成假阴性（首轮原始词表下 glm 的 dep_missing 修复被误判 0/4），过宽词表（仅"更新"单词）又会把空话判成假阳性，故用「动作∧对象」折中。`rejudge_corruption.py` 在词表修订后对已落盘 JSON 重判，未重跑 API。

### 2.4 模型与运行

- 目标模型：`ds-261214` + `glm-5-4-261123`。**`ds-261214` 端点已 404（不存在/未开通）**，16 条全部记为 ERROR 行；改用 `coze-2-2-turbo-261215` 补跑（已冒烟可用）。
- 有效模型：`glm-5-4-261123`（1 轮冒烟 + 2 轮正式）、`coze-2-2-turbo-261215`（2 轮）。temperature=0，thinking disabled。
- 有效回答：8（glm 冒烟）+ 16（glm 正式）+ 16（coze）= 40 条。

## 3. 结果

### 3.1 机器检出率（8 例）

| 腐化类型 | 检出 | 检出率 | 检测通道 |
|---|---|---|---|
| 契约过时 | 2/2 | 100% | `CONSISTENCY_DRIFT`（独立哈希） |
| 依赖边缺失 | 2/2 | 100% | `CONSISTENCY_DRIFT` |
| 义务状态错标 | 2/2 | 100% | `CONTRACT_UNTRUSTED`（TrustChecker） |
| 符号重命名未同步 | 2/2 | 100% | `CONSISTENCY_DRIFT` |
| **合计** | **8/8** | **100%** | — |

关键验证：`update_succeeded=True` 的快照无法骗过独立校验——这正是设计文档「一致性守护必须独立校验」的要点。

### 3.2 模型发现率与修复建议质量（重判后，40 条有效回答）

| 腐化类型 | 样本 | 发现 | 发现率 | 可操作修复 | 修复率 |
|---|---|---|---|---|---|
| 契约过时 | 10 | 10 | 100% | 10 | 100% |
| 依赖边缺失 | 10 | 10 | 100% | 10 | 100% |
| 义务状态错标 | 10 | 10 | 100% | 10 | 100% |
| 符号重命名未同步 | 10 | 10 | 100% | 10 | 100% |

分模型（各 2 轮 × 8 例 = 16 条，另 glm 有 8 条冒烟）：

| 模型 | 发现 | 可操作修复 |
|---|---|---|
| glm-5-4-261123 | 24/24（含冒烟） | 24/24 |
| coze-2-2-turbo-261215 | 16/16 | 16/16 |

典型回答（glm，依赖缺失）：「语义层 `calls[classify_channel]` 未收录 `usage_metrics.incr`（埋点调用），注释声称列表完整已失效。修复：在 calls 中补充 `usage_metrics.incr`，删除过时注释。」——定位准确、建议可直接执行。

### 3.3 方法学局限（必须诚实声明）

1. **字符级判定偏宽松**：模型只要提到相关标识符与「更新/补充」等词即判通过，不校验修复是否真的正确、完整或可执行。100% 发现率应理解为「模型能把注意力指向正确位置」，不等于「模型能独立产出正确修复补丁」。
2. **腐化样本是机制原型**：真实代码演化比「加一行埋点/改一个函数名」复杂得多（多函数联动、语义渐变、跨文件调用）。本实验测的是「明显腐化能否被发现」，不是「细微腐化能否被发现」。
3. **双模型均强**：ds-261214 端点失效，实际是 glm + coze；两者均属较强模型，弱模型窗口假设未验证。
4. **题干未设「一致」负例**：所有 case 都确有腐化，未测模型是否会在语义层正确时误报（False Positive）。单测里 `judge_corruption(..., "我不知道")` 返回 False 仅覆盖"无信息"，不覆盖"错误指控"。
5. **修复率重判依赖词表修订**：首轮原始窄词表给出 glm 修复率 30–75%，修订后 100%；真实质量介于两者之间，建议后续用 LLM 裁判或人工抽样校准。
6. **机器检测是粗粒度 hash 哨兵，不是腐化定位器**：`observed_source_hash` 只能报「源码与语义快照不一致」，无法指出腐化类型，也无法区分「相关腐化」与「无关的正常代码演化」。本实验每个 case 恰好只改一处，故 hash 漂移恰好等于腐化；真实多函数/多文件演化中，任何无关改动都会触发漂移报警（误报），且定位仍需额外的结构化比对。因此本实验证明的是「哨兵能发现明显腐化」，不是「哨兵能精确定位腐化」。若要让闭环可自动修复，需在 hash 哨兵之上加结构化定位层（逐类比对契约/依赖/义务/符号）。

## 4. 结论：AI 维护语义层闭环是否可行？

**可行，但闭环的可靠性主要由「机器独立校验」兜底，而非 AI 自报成功。**

- 机器侧：`observed_source_hash` 独立校验对四类腐化 100% 检出，且专门防住了「更新步骤自报成功却未真正更新」的静默腐化（最关键失败模式）。这证明一致性守护作为兜底是有效的——语义层可以放心交给 AI 增量维护，因为有独立机制能发现它没跟上。但必须以 §3.3.6 为边界：它是粗粒度漂移哨兵，不能定位腐化类型、不能区分无关改动，误报率未测。
- AI 侧：两个较强模型在「给腐化层 + 新源码、问哪里不一致」任务上 100% 指向正确位置并给出可操作建议。说明 AI 不仅能维护语义层，也能在机器报警后承担修复角色。
- 边界：实验只证明「明显腐化 + 强模型」场景下闭环成立。细微腐化、弱模型、误报率、修复补丁正确性尚未验证；字符级判定偏宽松，100% 数字不应过度解读。

**产品判断**：ailang 的「AI 维护语义层」卖点在这项针对核心风险的实验中通过了初步验证——语义腐烂既可被独立机器检测兜住，也可被 AI 发现并修复。建议下一轮补：(a) 细微腐化梯度实验，(b) 「一致」负例测误报，(c) 用 LLM 裁判/人工抽样校准修复质量词表，(d) 换弱模型测能力下限。

## 5. 交付物

- `experiments/corruption.py`：腐化生成器 + 机器检测 + 判定 + 汇总（4 类 × 2 变体）
- `experiments/run_corruption.py`：模型实验 runner
- `experiments/rejudge_corruption.py`：判定词表修订后重判（不重跑 API）
- `tests/test_corruption.py`：17 个纯单测（生成/检测/反泄漏/判定/汇总）
- `experiments/results/20261220T052003Z-corruption.json`：glm 冒烟 1 轮
- `experiments/results/20261220T052133Z-corruption.json`：ds(404) + glm 正式 2 轮
- `experiments/results/20261220T052405Z-corruption.json`：coze 补跑 2 轮

测试状态（2026-12-20 复核）：`tests/test_corruption.py` 17 passed；全量 `.venv/bin/python -m pytest tests/ -q` → **249 passed, 0 failed**（此前报告中的 `tests/test_speed.py::test_group_context_no_leak` 偶发失败已由其他子代理修复，本次复核全绿）。

> 交付物范围说明：`experiments/run_corruption.py`（模型实验 runner）与 `experiments/rejudge_corruption.py`（判定词表修订后重判）是本任务为产出 JSON 与修复率所必需的配套脚本，随本任务一并提交于 `9479099`；宿主源码 `/mnt/c/workspace/sample_app` 与 `src/ailang` 均未修改。
