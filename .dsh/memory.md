# 工作区开发记忆

> 工作区: C:\wwwroot
> 更新: 2026-12-19
> 本文件由 dsh-wsmem 在新会话开始时**一次性**注入（进入持久历史，不重复计价）。
> 只写「新会话必须知道、否则会走弯路」的内容；一条事实一行，不写过程叙事。

## 是什么
ailang：面向 AI 读写的外挂式语义语言，以 AI 为第一读者/作者、人只审核；挂载宿主语言（Python 优先）复用生态，不另起炉灶。目标在开源平台发布、辅助 AI 开发、帮助他人——不是解决学生自用项目问题；服务对象=真实长期演化的多 agent 代码库。 @2026-12-19

## 运行
- 装依赖: `python3 -m venv .venv && .venv/bin/pip install pytest -i https://pypi.tuna.tsinghua.edu.cn/simple`（默认 PyPI 源在本机超时/包损坏，必须用清华镜像） @2026-12-19
- 测试: `.venv/bin/python -m pytest tests/ -q` → 180 passed, 0 failed，13 模块 100% 覆盖（venv 是 Linux/WSL 侧的，须从 WSL 跑，Windows 侧无 python.exe） @2026-12-20

## 关键路径
| `tests/` | 180 个 pytest 测试（含 test_coverage_gaps.py 补盲区），13 模块 100% 覆盖 |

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

## 模型矩阵实验 day2 晚（2026-12-19）
- 可用 7 模型探测确认；deepseek economy 与标准版**同权重**（官方），后续不必双测；画像题（tasks_profile.py 10 题）5 模型全满分无区分度，弃用为正式基准但代码保留。 @2026-12-19
- 模型定位（外部调研）：deepseek-v4-1-flash-261214=552B MoE 短任务强/长视野弱；glm-5-4=Loop Transformer 旗舰编码 71；doubao-lite=无独立评测能力未知。详见 `experiments/results/day2-model-matrix-report.md`。 @2026-12-19
- **explore-v1 扩题固化完成（explore2）：10 题 × 2 轮 × 3 组，A 0% < B2 < B ≈ 100% 跨模型稳定复现**。glm-5-4: A 0/20, B2 16/20 (80%), B 20/20；ds-261214: A 0/20, B2 11/20 (55%), B 19/20 (95%)。B−B2 增量可归因：裸清单推不出依赖边/异常继承/缓存命中后校验。doubao 未跑（账号限额）。报告 `experiments/results/explore2-report.md`。 @2026-12-20
- B3 定向提示 glm 5/5（修复 R5）vs doubao day1 负迁移——契约提示价值与模型能力**分形态**非单调负相关；强模型不被带偏且受益。 @2026-12-19
- deepseek-261214 realbugs 全对（关 thinking 也全对），开 thinking 反而 B 组掉 1 题、token ×4.5——**生产配置应关 thinking**；该模型基座过强不适合做语义实验载体，首选 glm/doubao。 @2026-12-19
- 工具：run_realbugs.py 加 --groups/--thinking；run_explore.py 加 --rounds。 @2026-12-19

## multibugs(M4) 多瑕疵选最严重 + 新额度模型对比（2026-12-20 凌晨）
- N4 型扩做完成：`multibugs.py` 4 题（M1=sqlite OOB 重 build/M2=PASV 信任/M3=SM2 长度/M4=整数溢出），每题 2-3 个真实瑕疵，判定只认最严重项。12 单测，全量 151 passed。报告 `experiments/results/multibugs-report.md`。 @2026-12-20
- M4 结果（4 题×3 组×2 轮）：**ds-261214 = coze-2-2-turbo 100% > doubao-2-2-turbo≈glm-5-4 88% > glm-5-3-flash 75%**。A 组 75-100%——给源码的审查任务语义层无增量甚至略负（glm-5-3-flash B 62%<A 75%），再次确认语义层收益只在 explore/盲定位。 @2026-12-20
- N4 失败模式精确复现：glm-5-3-flash 在 M1 把「位置语义」当最严重缺陷漏掉 OOB——缺陷严重性排序是独立能力维度。 @2026-12-20
- **M3 题有歧义**（明文膨胀 vs out 容量无验证两条可辩护路径，词表组3 过宽都放行），区分度部分来自题目；下轮改题干消歧义。 @2026-12-20
- 新可用额度模型（已冒烟）：`doubao-seed-2-2-turbo-261215`、`coze-2-2-turbo-261215`、`glm-5-3-flash-260828`（均方舟，未激活的还有 kimi-k3-1-pro/doubao-2-1-pro/turbo/qwen3-32b/glm-4-5-air）。doubao-lite 账号安全体验模式限额暂停仍未恢复。 @2026-12-20
- 模型特性（外部核实）：coze-2-2-turbo=Coze 首款企业编码模型，与 Seed-2.2-turbo 同价同规格 1M ctx ¥3/¥15（Arena WebDev 1672 第 25，MathBench 29.8/29.1，Hard=0）；glm-5-3-flash=320B/18B 混合注意力开源（官方称接近 Opus 4.8，本工作区实测缺陷排序最弱）。画像题 3 新模型全 10/10，无区分度正式退役。 @2026-12-20
- **语义层错配干扰发现**：语义层是 tg-search 的而代码是 C 时，coze 直接答「不知道」，ds/glm 鲁棒——语义层需带适用范围元数据（ailang 设计启示）。 @2026-12-20
- 下一步：M3 修题消歧义；explore2 的 doubao 补跑（等账号恢复）；测「快」（多轮 agent 探索轮次）。 @2026-12-20
## realbugs2 混淆重建基准（2026-12-20 凌晨）
- 按用户要求避开 Linux 内核（上下文重）；选 5 个单函数自洽权威漏洞（curl×2/libssh2/sqlite/openssl）做**标识符混淆重建**防背题，判定只看机制不看 CVE 名；防背题/防泄露 9 单测。 @2026-12-20
- 结果（重判 N2 词表后）：ds-261214 A4/B2 5/B5/B3 5（B2 最佳性价比 6671tok）；glm A4/B2 4/B5/B3 4（N4 恒败）；doubao 2-3/5 垫底。完整报告 `experiments/results/realbugs2-report.md`。 @2026-12-20
- 关键发现：①混淆重建有效——ds 在 v1（原版）全对但本轮 N4 恒败，v1 高分含记忆成分；②缺失型缺陷任务上裸清单再次≥完整层；③N4（UTF-8 截断越界读）是优秀区分题：3 模型 12 组 9 败，失败模式=找到瑕疵但没识别最严重安全后果；④B3 无增量（day1 的 B3 修复 R5 未复现）；⑤doubao 连导航收益都不稳定，「弱模型窗口」假设继续无证据。 @2026-12-20
- 累计 realbugs 10 题结论定型：缺失型任务裸清单最优，语义层稳定收益仅在探索/盲定位（explore-v1 0%→75%→100%）。模型分层：ds-261214≈glm>doubao。 @2026-12-20

- `_safe_predicate`（contracts.py）曾不接收 kwargs，导致带 kwargs 的前置/不变量谓词 TypeError 被静默吞成"违反"——已修复（签名加 **kwargs 并透传）；回归覆盖在 test_coverage_gaps.py。 @2026-12-20
