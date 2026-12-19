## archived 2026-12-19 23:21

## 第一轮 A/B 实验（2026-12-19）
- 结果：两轮独立运行（doubao-seed-2-1-lite-260915，temperature=0）判定器修正后一致：A 解决率 0.80 / B 1.00，定位 IoU A 0.8611 / B 0.8833，B 多耗 ~3400 token（语义层 2108 字符≈690 token/任务）。唯一稳定差异=T5（5 能力→parser 配对），A 漏 `_parse_translation`，B 答对。 @2026-12-19
- 结论强度：弱正向信号，不足以验证核心假设。局限=5 任务/1 模型/2 轮、语义层含功能视图软提示（导航价值 vs 语义机制未隔离）、判定器为字符串规则（已修正 4 次误判）、未换模型重测、单项目。详见 `experiments/results/round1-report.md`。 @2026-12-19
- 实验代码：`experiments/run_round.py`（A/B runner，源码片段两组一致，唯一变量=语义层）、`experiments/semantic_layer.py`（由 ailang IR/契约/查询/任务视图/tokenopt 承载，刻意不写任务答案、不按 T1/T5 编号切片）、`experiments/runtime.py`（固化判定器+脱敏落盘）、`experiments/rejudge.py`（对原回答重判，不重打 API）；`tests/test_experiment_runner.py` 7 测试防答案泄露与判定误判。全量 67 passed。 @2026-12-19
- 安全：结果 JSON 只含源码节选与模型回答，实测真实 key 串零命中；`.env` 保持 git 忽略。用户要求"注意输出到上线"，所有产物按可开源标准脱敏。 @2026-12-19
- 下一步：①隔离实验（B2 组=裸函数清单，归因导航 vs 语义机制，当前最关键缺口）②加难 5-8 题消天花板效应 ③扩第二个项目 ④用 TaskView 切片把语义层压到 ~400 字符/任务。 @2026-12-19

## archived 2026-12-19 23:21

## 第二轮实验：扩展任务集 + 换模型（2026-12-19）
- 任务集扩到 15 题（`experiments/tasks_v2.json`，T6-T15 新增：异常层级/缓存键/prompt 构造/常量/质量映射/调用链）；判定器按新题扩展，共修 6 处过严规则（T1/T2/T3/T4/T6/T11/T7），全部有单测。 @2026-12-19
- 模型：doubao-seed-2-1-lite-260915 + deepseek-v4-1-flash-economy-261214（用户开通后生效，21:30 探测确认）；每模型 2 轮。 @2026-12-19
- 最终结果（源码片段截断 bug 修正后 4 轮）：A 93.3% / B 100% 全部一致，A 唯一失败恒为 T5（_parse_translation 配对），B 全对；ΔIoU +0.0019~+0.063；Δtoken +16~17K（语义层 3241 字符≈1090 token/任务）。证据升级为"跨模型可复现正向信号"，仍未验证核心假设（单题差/软提示未隔离/天花板效应）。详见 `experiments/results/v2-report.md`。 @2026-12-19
- 教训：①源码片段边界截掉关键行会让严谨模型（deepseek）答"看不到"而爱猜的模型（doubao）碰对——片段必须覆盖答案依据；②火山方舟开通模型后需重新探测（此前 7 个 deepseek 全 NOT_ACTIVATED，20 分钟后 economy 两个可用）。 @2026-12-19
- 新工具：`experiments/compare_runs.py`（多轮汇总）、`tasks_v2.json`、`tests/test_experiment_runner.py` 16 测试；全量 78 passed。 @2026-12-19

## archived 2026-12-19 23:21

## 机制敏感型任务 v3（2026-12-19）
- 任务形式：6 题 bug 变体辨析（V1-V6，`experiments/tasks_v3.json` + `variants.py`），每题给原版区段+变体片段，问行为差异/线上后果；每变体对应语义层一条契约义务。runner=`run_v3.py`。 @2026-12-19
- 结果（2 模型，重判修正 V1 判定器词表一次）：三组解决率全部 100%（变体题对这两个模型仍太易，diff 相邻呈现一眼可见）；但定位 IoU 首次出现 B>A 跨模型一致增量（doubao +0.125，deepseek +0.222），B2 介于两者间——机制是"用词召回"，非推理正确率。 @2026-12-19
- 结论与 v3-report 相同：正确率无差异、完整层每任务多 ~1100 token 成本效益为负；下一步若继续分离需不给原版对照或把 bug 藏进跨函数交互处。 @2026-12-19
- 测试全量 86 passed（新增 9 个 V1-V6 判定/防泄露测试）；已 commit b5f0a9e。 @2026-12-19

## archived 2026-12-19 23:21

## 评测脚手架（2026-12-19）
- `experiments/`：指标模块 `metrics.py`（解决率/集合IoU/token统计，按 A/B 与 model 分组对比）、`tasks.json`（5 个实验任务定稿，标准答案来自 tg-search 源码只读分析）、`check_tasks.py`（清单自检）、`smoke_ark.py` / `probe_models.py`（API 冒烟）。`pyproject.toml` 的 pythonpath 已含 ".", `tests/test_experiments.py` 5 个测试全绿；全量 60 passed。 @2026-12-19
- 5 个任务要点：T1 云端兜底 `_call_cloud`/`_fallback_or_raise`（429 不兜底）；T2 `RiskyDecision` 四字段与 `parse_decision` 校验；T3 陷阱题=`translate_text` 空输入抛错不是返回空串；T4 `classify_channel` 缓存命中仍严格校验、非法则重请求写回；T5 5 个能力→parser 配对（risk/review→parse_decision, channel→parse_channel_category, translate→_parse_translation, quality→parse_quality）。 @2026-12-19

