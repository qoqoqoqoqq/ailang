# 工作区开发记忆

> 工作区: C:\wwwroot
> 更新: 2026-12-19
> 本文件由 dsh-wsmem 在新会话开始时**一次性**注入（进入持久历史，不重复计价）。
> 只写「新会话必须知道、否则会走弯路」的内容；一条事实一行，不写过程叙事。

## 是什么
ailang：面向 AI 读写的外挂式语义语言，以 AI 为第一读者/作者、人只审核；挂载宿主语言（Python 优先）复用生态，不另起炉灶。目标在开源平台发布、辅助 AI 开发、帮助他人——不是解决学生自用项目问题；服务对象=真实长期演化的多 agent 代码库。 @2026-12-19

## 运行
- 装依赖: `python3 -m venv .venv && .venv/bin/pip install pytest -i https://pypi.tuna.tsinghua.edu.cn/simple`（默认 PyPI 源在本机超时/包损坏，必须用清华镜像） @2026-12-19
- 测试: `.venv/bin/python -m pytest tests/ -q` → 55 passed, 0 failed @2026-12-19

## 关键路径
| 路径 | 作用 |
|---|---|
| `docs/superpowers/specs/2026-12-19-ai-language-design.md` | 设计文档：意图/方案4多语言语义外挂层/功能清单(P0/P1/P2)/实现状态 |
| `src/ailang/diagnostics.py` | P0-1 机器可读错误协议（JSON 诊断、严重度过滤、修复建议） |
| `src/ailang/contracts.py` | P0-2 契约验证 + 自动修复闭环 |
| `src/ailang/effects.py` | P0-3 Effect 标注（副作用/访问控制/并行分析） |
| `src/ailang/constraints.py` | P0-4 约束解码语法（JSON Schema/正则编译与校验；仅语义层，拒绝宿主语言作用域） |
| `src/ailang/trust.py` | P0-5 契约可信机制（义务三态/分步生成/交叉验证/空洞契约报警/双模式） |
| `src/ailang/uncertainty.py` / `consistency.py` / `query.py` | P1 不确定性量化（绑定义务三态、高亮仅假定）/ 一致性守护（独立校验）/ 结构化查询 |
| `src/ailang/taskview.py` / `tokenopt.py` / `crosslang.py` / `history.py` | P2 任务视图 / Token 优化 / 跨语言 IR / 演化历史 |
| `tests/` | 55 个 pytest 测试（含 test_trust.py / test_spec_revisions.py / test_p1_trust_integration.py），覆盖全部 12 模块 |
| `README.md` | 快速开始 + 功能清单 + 示例 |

## 当前状态
- 全部 12 个功能模块已实现（新增 P0-5 trust），55 测试全绿 @2026-12-19
- 下一步: 用项目所有者提供的 1 个 AI 开发小项目做 MVP 验证（核心假设=AI 维护的语义层让 agent 更快/更准，必须 A/B 实验验证、换模型重测）；宿主 adapter 挂载；审核 UI。实验主体=所有者手头项目，不自行造小项目。 @2026-12-19
- 阻塞: 无（唯一待办=用户开通豆包模型服务） @2026-12-19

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
- 实验 LLM=火山方舟豆包，配置在 `C:\wwwroot\.env`（git 已忽略）；`ARK_BASE_URL=https://ark.cn-beijing.volces.com/api/v3`，模型填 `ARK_MODEL`。Key 有效（Models API 可用）但账号未开通任何模型（8 个候选全 NOT_ACTIVATED）；开通模型或用 ep- Endpoint ID 后重测冒烟即解除。失效条件：账号开通新模型。 @2026-12-19
- 安全约束：该 key 曾在对话中贴出，试用后须到控制台轮换；代码只读环境变量、不打印完整 key。 @2026-12-19
- 实验主体=`C:\gotmp\tg-search`（Telegram 搜索引擎，108 测试文件）；AI 链路在 `app/services/phone_ai.py`（云兜底 `_call_cloud` + `_fallback_or_raise`）与 `ai_review.py`。5 个任务已定稿（见 `experiments/tasks.json`）。 @2026-12-19

## 评测脚手架（2026-12-19）
- `experiments/`：指标模块 `metrics.py`（解决率/集合IoU/token统计，按 A/B 与 model 分组对比）、`tasks.json`（5 个实验任务定稿，标准答案来自 tg-search 源码只读分析）、`check_tasks.py`（清单自检）、`smoke_ark.py` / `probe_models.py`（API 冒烟）。`pyproject.toml` 的 pythonpath 已含 ".", `tests/test_experiments.py` 5 个测试全绿；全量 60 passed。 @2026-12-19
- 5 个任务要点：T1 云端兜底 `_call_cloud`/`_fallback_or_raise`（429 不兜底）；T2 `RiskyDecision` 四字段与 `parse_decision` 校验；T3 陷阱题=`translate_text` 空输入抛错不是返回空串；T4 `classify_channel` 缓存命中仍严格校验、非法则重请求写回；T5 5 个能力→parser 配对（risk/review→parse_decision, channel→parse_channel_category, translate→_parse_translation, quality→parse_quality）。 @2026-12-19
