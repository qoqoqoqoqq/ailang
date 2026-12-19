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

## 隔离实验（2026-12-19）
- 设计：三组 A（无辅助）/B2（裸符号清单 600 字符≈200 token）/B（完整语义层 3241 字符），归因 B2−A=导航效应、B−B2=语义机制效应。runner 支持 groups=A/B2/B；`render_bare_list` 与完整层共享同一符号集。 @2026-12-19
- 结果（2 模型）：A 93.3%（恒败 T5）→ B2 100% → B 100%；B2 与 B 完全相同。**当前可观测收益全部来自导航效应（符号索引），契约/依赖/视图无可测增量**；deepseek 的 B2 IoU(0.8611) 甚至低于 A(0.887)。修正 T10 判定器"不报错"误判（规则已记录+单测）。 @2026-12-19
- 结论：数据支持的定位是"自动维护的符号索引帮助 AI 探索代码库"，非"结构化语义层帮助 AI"；README 写后者会误导。机制价值需生成/修改类任务（带 bug 变体源码辨析）才可能显形；裸清单应是 tokenopt 默认起点。详见 `experiments/results/isolation-report.md`。 @2026-12-19

## 真实 bug 基准 realbugs v1（2026-12-19）
B3 组追加实验（语义层+定向提示"对照契约查缺失校验"，防泄露单测）：doubao A 5/5 / B2 4/5 / B 2/5 / B3 3/5；deepseek 全对。结论：定向提示修复局部失败（doubao R1）但领域知识缺口仍在（R2 Cookie），且 doubao B3/R5 实证负迁移——把 tg-search 语义层义务硬套到无关 asyncio 代码上产出系统性错误结论。三轮合并最终结论：语义机制在缺失型缺陷上的价值假设被否定；负向契约需语义层升级为可跨项目泛化的约束知识库才可再验证。判定器 R1 修 2 次过严（3 条可接受触发路径），94 单测，commit ca9b395。 @2026-12-19
- 模型特性备注（用户提供）：deepseek-v4-1-flash-economy-261214 为小参数 flash 定位、靠思考补性能，编程能力达闭源旗舰末尾；实验中 thinking 已禁用，其 realbugs 全对属基座能力。语义辅助价值窗口可能在弱模型上（doubao 波动大），未直接验证。 @2026-12-19
- 当日总结与明日目标文档：`experiments/results/day1-summary-and-tomorrow.md`。明日优先级：①扩 realbugs 到 15-20 题×2轮（出"语义辅助×模型能力"矩阵）②测"快"（探索型任务：语义索引能否减少探索轮次/累计 token——核心假设未验证的另一半）③deepseek 开 thinking 重跑 realbugs ④2×2 归纳"语义索引价值与模型能力负相关"。 @2026-12-19
- 资源状态：火山方舟免费额度已用尽（当日 4 轮实验），API 实验暂停至次日；今日 commits：b5f0a9e/dcf113c/ca9b395。 @2026-12-19

## 模型矩阵实验 day2 晚（2026-12-19）
- 可用 7 模型探测确认；deepseek economy 与标准版**同权重**（官方），后续不必双测；画像题（tasks_profile.py 10 题）5 模型全满分无区分度，弃用为正式基准但代码保留。 @2026-12-19
- 模型定位（外部调研）：deepseek-v4-1-flash-261214=552B MoE 短任务强/长视野弱；glm-5-4=Loop Transformer 旗舰编码 71；doubao-lite=无独立评测能力未知。详见 `experiments/results/day2-model-matrix-report.md`。 @2026-12-19
- **explore-v1 新基准（无源码盲定位）跨 3 模型一致：A 0% → B2 75% → B 100%**；B2 恒败 E4（调用链），完整层依赖边有真实结构增量。首次严格证明符号索引核心价值=探索/盲定位。 @2026-12-19
- B3 定向提示 glm 5/5（修复 R5）vs doubao day1 负迁移——契约提示价值与模型能力**分形态**非单调负相关；强模型不被带偏且受益。 @2026-12-19
- deepseek-261214 realbugs 全对（关 thinking 也全对），开 thinking 反而 B 组掉 1 题、token ×4.5——全对是基座能力，**生产配置应关 thinking**；该模型基座过强不适合做语义实验载体，首选 glm/doubao。 @2026-12-19
- 工具：run_realbugs.py 加 --groups/--thinking；新增 run_explore.py + explore_tasks.py + 24 个判定器单测；全量 118 passed；commit 含 day2 报告。 @2026-12-19
- 下一步：explore 扩 8-10 题×2 轮固化 B>B2；glm 上验证 B3「缺失型缺陷+强模型」组合；测"快"（多轮 agent 探索轮次）。 @2026-12-19
