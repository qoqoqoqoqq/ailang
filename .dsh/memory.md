# 工作区开发记忆

> 工作区: C:\wwwroot
> 更新: 2026-12-19
> 本文件由 dsh-wsmem 在新会话开始时**一次性**注入（进入持久历史，不重复计价）。
> 只写「新会话必须知道、否则会走弯路」的内容；一条事实一行，不写过程叙事。

## 是什么
ailang：面向 AI 读写的外挂式语义语言，以 AI 为第一读者/作者、人只审核；挂载宿主语言（Python 优先）复用生态，不另起炉灶。目标在开源平台发布、辅助 AI 开发、帮助他人——不是解决学生自用项目问题；服务对象=真实长期演化的多 agent 代码库。 @2026-12-19

## 运行
- 装依赖: `python3 -m venv .venv && .venv/bin/pip install pytest -i https://pypi.tuna.tsinghua.edu.cn/simple`（默认 PyPI 源在本机超时/包损坏，必须用清华镜像） @2026-12-19
- 测试: `.venv/bin/python -m pytest tests/ -q` → 60 passed, 0 failed @2026-12-19

## 关键路径
| `tests/` | 60 个 pytest 测试（含 test_trust.py / test_spec_revisions.py / test_p1_trust_integration.py / test_experiments.py），覆盖全部 12 模块 + 实验指标 |

- 全部 12 个功能模块已实现（新增 P0-5 trust），60 测试全绿 @2026-12-19
- 下一步: 用项目所有者提供的 1 个 AI 开发小项目做 MVP 验证（核心假设=AI 维护的语义层让 agent 更快/更准，必须 A/B 实验验证、换模型重测）；宿主 adapter 挂载；审核 UI。实验主体=所有者手头项目，不自行造小项目。阻塞已解除：豆包模型已开通，冒烟通过，第一轮 A/B 实验已跑完（弱正向信号，样本不足）。 @2026-12-19
- 阻塞: 无（豆包模型已开通并冒烟通过，下一步=跑 MVP A/B 实验） @2026-12-19

## 约定与坑
- 用 tuple 存不可变集合字段，测试里比较空集合用 `not x` 而非 `== []`（frozen dataclass 用 tuple） @2026-12-19
- dataclass frozen 且有 list 字段时，用 `object.__setattr__` 在 `__init__`/`__post_init__` 初始化，避免可变默认值 @2026-12-19
- 本机 pip 直连 PyPI 超时且 hash 校验失败（网络中断），必须用清华镜像 `-i https://pypi.tuna.tsinghua.edu.cn/simple` @2026-12-19
- 用户定位：AI 读写为主，人仅审核；细粒度(函数/API级)语义由 AI 维护；双模式=严格(全AI)/宽松(人审核) @2026-12-19
- 反自欺：pytest 全绿只证明模块行为正确，不证明语义层让 AI 更准更快；A/B 验证需固定变量+换模型重测；小项目没出现语义腐烂≠问题不存在。详见设计文档「给后续 AI 的提醒」一节。 @2026-12-19

## 设计修订（外部核实后）
- 触发条件：改 `src/ailang/constraints.py` / `contracts.py` / `consistency.py` 或写项目说明时，先读设计文档的「外部核实与修订」一节。要点：约束解码仅限语义层、不约束宿主代码（arXiv:2606.21619）；契约需义务三态(已证明/运行时检查/仅假定)与可信机制=P0-5（对齐 Onus）；一致性守护需独立校验（arXiv:2607.25431）；核心差异=可挂到现有代码库（Onus 不支持渐进采用）。 @2026-12-19
- 外部核实修订均已同步到代码：`constraints.py` 新增 `ConstraintScope`（默认仅语义层，构造时拒绝宿主语言作用域）；新增 `trust.py` 实现 P0-5 契约可信机制（义务三态/分步生成/交叉验证/空洞契约报警/双模式，诊断码 `CONTRACT_UNTRUSTED`/`VACUOUS_CONTRACT`）；`consistency.py` 用 `observed_source_hash` 做独立校验；`uncertainty.py` 已绑定三态义务（仅 RUNTIME_CHECK/ASSUMED 可带不确定性，高亮仅假定与低置信），旧 `UNVERIFIED` 诊断码已删。 @2026-12-19

## 实验资源与验证（豆包 API）
- 实验 LLM=火山方舟豆包，配置在 `C:\wwwroot\.env`（git 已忽略）；`ARK_BASE_URL=https://ark.cn-beijing.volces.com/api/v3`，`ARK_MODEL=doubao-seed-2-1-lite-260915`（当前已开通且冒烟通过：`smoke_ark.py` 返回"收到"）。Models API 列出 55 个模型，但仅 lite-260915 实际开通；其余候选 NOT_ACTIVATED。探测脚本 `probe_models.py` 已改为从 Models API 动态枚举候选（支持 --limit/--stop-first），不再硬编码。 @2026-12-19
- 安全约束：该 key 曾在对话中贴出，试用后须到控制台轮换；代码只读环境变量、不打印完整 key。 @2026-12-19
- 实验主体=`C:\gotmp\tg-search`（Telegram 搜索引擎，108 测试文件）；AI 链路在 `app/services/phone_ai.py`（云兜底 `_call_cloud` + `_fallback_or_raise`）与 `ai_review.py`。5 个任务已定稿（见 `experiments/tasks.json`）。 @2026-12-19

## 评测脚手架（2026-12-19）
- `experiments/`：指标模块 `metrics.py`（解决率/集合IoU/token统计，按 A/B 与 model 分组对比）、`tasks.json`（5 个实验任务定稿，标准答案来自 tg-search 源码只读分析）、`check_tasks.py`（清单自检）、`smoke_ark.py` / `probe_models.py`（API 冒烟）。`pyproject.toml` 的 pythonpath 已含 ".", `tests/test_experiments.py` 5 个测试全绿；全量 60 passed。 @2026-12-19
- 5 个任务要点：T1 云端兜底 `_call_cloud`/`_fallback_or_raise`（429 不兜底）；T2 `RiskyDecision` 四字段与 `parse_decision` 校验；T3 陷阱题=`translate_text` 空输入抛错不是返回空串；T4 `classify_channel` 缓存命中仍严格校验、非法则重请求写回；T5 5 个能力→parser 配对（risk/review→parse_decision, channel→parse_channel_category, translate→_parse_translation, quality→parse_quality）。 @2026-12-19

## 第一轮 A/B 实验（2026-12-19）
- 结果：两轮独立运行（doubao-seed-2-1-lite-260915，temperature=0）判定器修正后一致：A 解决率 0.80 / B 1.00，定位 IoU A 0.8611 / B 0.8833，B 多耗 ~3400 token（语义层 2108 字符≈690 token/任务）。唯一稳定差异=T5（5 能力→parser 配对），A 漏 `_parse_translation`，B 答对。 @2026-12-19
- 结论强度：弱正向信号，不足以验证核心假设。局限=5 任务/1 模型/2 轮、语义层含功能视图软提示（导航价值 vs 语义机制未隔离）、判定器为字符串规则（已修正 4 次误判）、未换模型重测、单项目。详见 `experiments/results/round1-report.md`。 @2026-12-19
- 实验代码：`experiments/run_round.py`（A/B runner，源码片段两组一致，唯一变量=语义层）、`experiments/semantic_layer.py`（由 ailang IR/契约/查询/任务视图/tokenopt 承载，刻意不写任务答案、不按 T1/T5 编号切片）、`experiments/runtime.py`（固化判定器+脱敏落盘）、`experiments/rejudge.py`（对原回答重判，不重打 API）；`tests/test_experiment_runner.py` 7 测试防答案泄露与判定误判。全量 67 passed。 @2026-12-19
- 安全：结果 JSON 只含源码节选与模型回答，实测真实 key 串零命中；`.env` 保持 git 忽略。用户要求"注意输出到上线"，所有产物按可开源标准脱敏。 @2026-12-19
- 下一步：①隔离实验（B2 组=裸函数清单，归因导航 vs 语义机制，当前最关键缺口）②加难 5-8 题消天花板效应 ③扩第二个项目 ④用 TaskView 切片把语义层压到 ~400 字符/任务。 @2026-12-19

## 第二轮实验：扩展任务集 + 换模型（2026-12-19）
- 任务集扩到 15 题（`experiments/tasks_v2.json`，T6-T15 新增：异常层级/缓存键/prompt 构造/常量/质量映射/调用链）；判定器按新题扩展，共修 6 处过严规则（T1/T2/T3/T4/T6/T11/T7），全部有单测。 @2026-12-19
- 模型：doubao-seed-2-1-lite-260915 + deepseek-v4-1-flash-economy-261214（用户开通后生效，21:30 探测确认）；每模型 2 轮。 @2026-12-19
- 最终结果（源码片段截断 bug 修正后 4 轮）：A 93.3% / B 100% 全部一致，A 唯一失败恒为 T5（_parse_translation 配对），B 全对；ΔIoU +0.0019~+0.063；Δtoken +16~17K（语义层 3241 字符≈1090 token/任务）。证据升级为"跨模型可复现正向信号"，仍未验证核心假设（单题差/软提示未隔离/天花板效应）。详见 `experiments/results/v2-report.md`。 @2026-12-19
- 教训：①源码片段边界截掉关键行会让严谨模型（deepseek）答"看不到"而爱猜的模型（doubao）碰对——片段必须覆盖答案依据；②火山方舟开通模型后需重新探测（此前 7 个 deepseek 全 NOT_ACTIVATED，20 分钟后 economy 两个可用）。 @2026-12-19
- 新工具：`experiments/compare_runs.py`（多轮汇总）、`tasks_v2.json`、`tests/test_experiment_runner.py` 16 测试；全量 78 passed。 @2026-12-19

## 隔离实验（2026-12-19）
- 设计：三组 A（无辅助）/B2（裸符号清单 600 字符≈200 token）/B（完整语义层 3241 字符），归因 B2−A=导航效应、B−B2=语义机制效应。runner 支持 groups=A/B2/B；`render_bare_list` 与完整层共享同一符号集。 @2026-12-19
- 结果（2 模型）：A 93.3%（恒败 T5）→ B2 100% → B 100%；B2 与 B 完全相同。**当前可观测收益全部来自导航效应（符号索引），契约/依赖/视图无可测增量**；deepseek 的 B2 IoU(0.8611) 甚至低于 A(0.887)。修正 T10 判定器"不报错"误判（规则已记录+单测）。 @2026-12-19
- 结论：数据支持的定位是"自动维护的符号索引帮助 AI 探索代码库"，非"结构化语义层帮助 AI"；README 写后者会误导。机制价值需生成/修改类任务（带 bug 变体源码辨析）才可能显形；裸清单应是 tokenopt 默认起点。详见 `experiments/results/isolation-report.md`。 @2026-12-19

## 机制敏感型任务 v3（2026-12-19）
- 任务形式：6 题 bug 变体辨析（V1-V6，`experiments/tasks_v3.json` + `variants.py`），每题给原版区段+变体片段，问行为差异/线上后果；每变体对应语义层一条契约义务。runner=`run_v3.py`。 @2026-12-19
- 结果（2 模型，重判修正 V1 判定器词表一次）：三组解决率全部 100%（变体题对这两个模型仍太易，diff 相邻呈现一眼可见）；但定位 IoU 首次出现 B>A 跨模型一致增量（doubao +0.125，deepseek +0.222），B2 介于两者间——机制是"用词召回"，非推理正确率。 @2026-12-19
- 结论与 v3-report 相同：正确率无差异、完整层每任务多 ~1100 token 成本效益为负；下一步若继续分离需不给原版对照或把 bug 藏进跨函数交互处。 @2026-12-19
- 测试全量 86 passed（新增 9 个 V1-V6 判定/防泄露测试）；已 commit b5f0a9e。 @2026-12-19

## 真实 bug 基准 realbugs v1（2026-12-19）
B3 组追加实验（语义层+定向提示"对照契约查缺失校验"，防泄露单测）：doubao A 5/5 / B2 4/5 / B 2/5 / B3 3/5；deepseek 全对。结论：定向提示修复局部失败（doubao R1）但领域知识缺口仍在（R2 Cookie），且 doubao B3/R5 实证负迁移——把 tg-search 语义层义务硬套到无关 asyncio 代码上产出系统性错误结论。三轮合并最终结论：语义机制在缺失型缺陷上的价值假设被否定；负向契约需语义层升级为可跨项目泛化的约束知识库才可再验证。判定器 R1 修 2 次过严（3 条可接受触发路径），94 单测，commit ca9b395。 @2026-12-19
- 模型特性备注（用户提供）：deepseek-v4-1-flash-economy-261214 为小参数 flash 定位、靠思考补性能，编程能力达闭源旗舰末尾；实验中 thinking 已禁用，其 realbugs 全对属基座能力。语义辅助价值窗口可能在弱模型上（doubao 波动大），未直接验证。 @2026-12-19
- 当日总结与明日目标文档：`experiments/results/day1-summary-and-tomorrow.md`。明日优先级：①扩 realbugs 到 15-20 题×2轮（出"语义辅助×模型能力"矩阵）②测"快"（探索型任务：语义索引能否减少探索轮次/累计 token——核心假设未验证的另一半）③deepseek 开 thinking 重跑 realbugs ④2×2 归纳"语义索引价值与模型能力负相关"。 @2026-12-19
- 资源状态：火山方舟免费额度已用尽（当日 4 轮实验），API 实验暂停至次日；今日 commits：b5f0a9e/dcf113c/ca9b395。 @2026-12-19
