# 模型架构画像 × 语义辅助矩阵实验（day2 晚，2026-12-19）

## 一、模型调研结论（外部权威来源）

| 模型 | 架构 | 关键事实 | 来源 |
|---|---|---|---|
| deepseek-v4-1-flash-261214 | 552B MoE，激活 8-16B，CED 编码器-解码器架构 + FP4 KV 压缩 | DeepSWE 74-77%、Terminal-Bench 2.1 90.6%；**短板=长程多步任务**（Terminal-Bench 4.0 仅 42.3） | [arXiv:2609.19969](https://arxiv.org/html/2609.19969v1)、[baudwell](https://baudwell.com/blog/deepseek-v4-1-flash-coding) |
| deepseek-v4-1-flash-economy | **与标准版完全相同权重**，仅更便宜更慢 | 结论可直接并入标准版 | [火山方舟](https://ark.volcengine.com/region:cn-beijing/model/detail?name=deepseek-v4-1-flash-economy) |
| glm-5-4-261123 | Loop Transformer 旗舰（744B/40B 激活，28 层×2 循环） | BenchLeader 编码 71；长推理链优势 + "马拉松思考"倾向 | [z.ai](https://z.ai/blog/glm-5.4)、[benchleader](https://www.benchleader.com/compare/glm-5-3-vs-glm-5-4) |
| doubao-seed-2-1-lite-260915 | 未公开，全模态深度思考，1M 上下文 | 无独立编码评测——能力最未知 | [llminfo](https://llminfo.org/models/doubao-seed-2-1-lite)、[The Aggregate](https://theaggregate.ai/model?slug=doubao-seed-2-1-lite) |

基于调研放弃的测试：economy（同权重去重）；10 题画像基准（实测 5 模型全满分、重判后仍全满分，无区分度，代码留作 `tasks_profile.py`+`run_profile.py`）。

## 二、实验矩阵（本轮新增）

- **M1 realbugs**：glm-5.4 全四组、deepseek-261214 全四组（关 thinking）
- **M2 thinking 归因**：deepseek-261214 开 thinking，A/B 两组
- **M3 探索任务（新基准 explore-v1）**：4 题、**不给源码**，A=盲猜 / B2=裸符号清单 / B=完整语义层；3 模型 × 3 组

## 三、结果

### M1 realbugs（5 题，关 thinking）

| 模型 | A | B2 | B | B3 |
|---|---|---|---|---|
| doubao-lite（day1） | 5/5 | 4/5 | 2/5 | 3/5 |
| deepseek-economy（day1） | 5/5 | 5/5 | 4/5 | 5/5 |
| deepseek-flash-261214 | 5/5 | 5/5 | 5/5 | 5/5 |
| glm-5.4 | 5/5 | 4/5（R5,R2） | 4/5（R5） | **5/5** |

- deepseek-261214 全对=天花板，无关辅助 → 该模型不适合做语义辅助载体
- glm-5.4 出现首个**组间敏感案例**：B/B2 恒败 R5（asyncio 竞态），B3 定向提示修复它（B3 5/5）——契约义务提示在"该查什么"上对 glm 有正作用
- glm A 5/5 > B 4/5：完整层 token 负担仍然轻微有害（与 day1 doubao 一致）

### M2 thinking 归因（deepseek-261214）

| 组 | A | B | tokens |
|---|---|---|---|
| 关 thinking | 5/5 | 5/5 | 4558 |
| 开 thinking | 5/5 | **4/5（R2）** | 20528（A）/ 27014（B） |

- day1 的"全对"是**基座能力**，不是思考链的功劳；开 thinking 反而在 B 组引入 1 处失败（过度验证），token 成本 ×4.5。**结论：生产配置应关 thinking**。

### M3 explore-v1（无源码盲定位）——本轮最重要的结果

| 模型 | A 盲猜 | B2 裸清单 | B 完整层 |
|---|---|---|---|
| deepseek-261214 | 0/4 | 3/4 | **4/4** |
| doubao-lite | 0/4 | 3/4 | **4/4** |
| glm-5.4 | 0/4 | 3/4 | **4/4** |

- **跨 3 模型完全一致**：盲猜 0% → 裸清单 75% → 完整层 100%
- B2 的恒定失败=E4（调用链）：裸清单只给符号名，模型链不上 `_fallback_or_raise`（把 `_call_cloud`/`parse_decision` 直接接到入口）；完整层的**依赖边**（"谁调用谁"）恰好补上这一环
- token 成本：B2 ~1870 / B ~5700（差 ~3800 tok/任务）；但 A 组答非所问的浪费也说明：**没有索引时模型不是"省 token"而是"产出幻觉答案"**

## 四、合并结论（证据升级）

1. **语义索引的核心价值=盲定位/探索**（跨 3 模型可复现，首次出现 B>B2 的稳定增量）。day1 结论"全部收益=导航效应"仍然成立，但现在导航效应本身有了严格证明：无片段任务上 0%→100%。
2. **依赖边（结构）有真实增量**，但只在"需要调用链"的问题上显形——这是裸清单结构上做不到的。
3. **B3 定向提示对强推理模型（glm）有正作用**（修复 R5），对弱模型（doubao day1 负迁移）有害——**语义辅助价值与模型能力的关系不是单调负相关，而是分形态**：导航对全体有益；契约提示只在模型有足够推理力时不被带偏。
4. deepseek-261214 基座过强（天花板），后续语义实验载体首选 **glm-5.4 或 doubao-lite**；thinking 一律关闭。
5. 成本画像：glm 输出最慢（2.5s/题）输出最多；deepseek flash 最快最省；doubao 居中。

## 五、产物

- 代码：`experiments/tasks_profile.py`、`run_profile.py`、`explore_tasks.py`、`run_explore.py`；`run_realbugs.py` 新增 `--groups`/`--thinking`
- 判定器单测：`tests/test_profile_judge.py`（17）、`tests/test_explore_tasks.py`（7，含防泄露）；全量 **118 passed**
- 结果：`experiments/results/*rb-glm54*`、`*rb-ds261214*`、`*rb-ds-think*`、`*explore-*.json`
- 下一步：①explore 扩到 8-10 题×2 轮固化 B>B2 结论；②B3 定向提示在 glm 上验证"是否只在缺失型缺陷+强模型"组合有效；③测"快"（多轮 agent 探索任务中索引能否减少轮次）
