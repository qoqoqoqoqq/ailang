# ailang 开发方向补充调研（备用引擎重跑版，2026-12-22）

> 背景：2026-12-22 首轮网络调研（research 工具，exa 单引擎）各路仅 2 个来源、证据强度低，且 tavily/searxng/ddg/you/agy 多个引擎瞬态失败或超时。本轮改用备用引擎（bing / anysearch / exa 兜底）重跑，补齐证据面后写入本文档。与 `2026-12-20-oss-landscape.md` 互补：那份覆盖已知生态，本文聚焦**旧报告之外的新方向**。
>
> **数据口径**：所有外部内容按不可信数据处理，仅作事实引用；star/许可未逐一核实，引入前需按惯例补许可核查（尤其 GPL 红线）；查不到的一律标注，未编造。

---

## 0. 一页纸结论（新方向按落地优先级）

| 优先级 | 新方向 | 关键外部证据 | 对 ailang 的落点 |
|---|---|---|---|
| **P1 推荐** | **Spec 驱动验证门禁（brownfield）** | AWS 2026-12 生产案例；GitHub Spec Kit 生态成熟；onspec 对 PR 逐验收标准三态判定 | 语义层=从代码反推的 spec，加 `verify` 端点/CI 门禁，PR 级契约比对输出三态 |
| **P1 推荐** | **Spec 驱动属性测试（Spec-Driven PBT）** | arXiv 2611.15920（**已被 NeurIPS 2026 收录**） | 契约/义务字段→自动派生 PBT 属性，把"仅假定"义务升级为"运行时检查" |
| **P2 观察** | **代码图 token 收益的行业级质疑与独立评测** | TypeTrace 预注册评测：头部工具宣称 "~63× fewer tokens" 的基线常不是开发者心中的基线 | 诚实披露 + 独立 A/B 本身就是 ailang 的差异化卖点；照 TypeTrace 的预注册协议设计实验 |
| **P2 观察** | **代码图信号消融研究（哪个图信号值得花 token）** | cgraphy（Zenodo 2026-07）：单独量化 contains/calls/imports/inherits 各信号收益 | 直接指导语义层视图的"哪些分区默认给、哪些按需 hydrate" |
| **P2 观察** | **契约即版本化文件（contract-as-code）** | contract-kit（conkit）把源码签名捕获为 git 版本化契约 | 契约外置为 repo 内版本化文件，可能是比扩展 semantic-layer.json schema 改动更小的路线 |
| **P2 观察** | **混合检索（结构+embedding）** | neuralmind v4.12：hybrid 检索为默认，本地 embedding 做"语义相近决策"排序 | 红线：embedding 只能做检索排序层，不可替代语义层（有损、无法 hash 校验） |
| **P2 观察** | **轨迹级 agent 评测** | AgentLens（EMNLP 2026 industry track）；HAL（Princeton，arXiv 2510.11977，21730 rollouts） | A/B 实验指标从"通过+token"扩展到轨迹级评审；HAL 发现 token 与准确率正相关（9 基准中 6 个）可作行业佐证 |

已确认的既有方向（本轮再获印证，不重复展开）：token 预算视图、一致性守护、LSP 薄适配层。

---

## 1. Spec 驱动开发与验证门禁（P1）

**生态现状**：
- GitHub [Spec Kit](https://github.com/github/spec-kit)（官方开源）已成为 spec-driven development（SDD）的标准工具包：给 AI coding agent 提供结构化流程、可复用模板和文档化产出。微软开发者博客有官方介绍（[Diving Into Spec-Driven Development With GitHub Spec Kit](https://developer.microsoft.com/blog/spec-driven-development-spec-kit/)）。
- [AWS 2026-12 生产案例](https://aws.amazon.com/blogs/migration-and-modernization/agentic-validation-for-specification-driven-development-with-a-production-case-study/)：在 Prime Video 计费服务现代化中用 agentic validation 抓出验证顺序 bug；明确区分 greenfield（spec 先行）与 brownfield（从既有代码反推 spec 再验证）两种模式——**ailang 属于后者**。
- [onspec](https://github.com/Avant-Concepts-LLC/onspec)：CLI + GitHub Action，对 PR 的 spec 文档（Markdown + YAML frontmatter）逐验收标准给出 **met / unmet / uncertain** 判定并附证据，自称 "Specs that refuse to drift"。

**对 ailang 的落点**：语义层本身就是 brownfield 场景"从代码反推的 spec"。可加 `verify` 端点（呼应 2026-12-20 报告里 Onus ledger 的 `verify` 端点建议）：PR 级比对语义层契约与实际代码改动，逐函数输出三态判定 + 证据。这是竞品（CodeGraph / Codebase-Memory）都没有的形态。

## 2. Spec 驱动属性测试（P1）

- [Spec-Driven PBT (arXiv 2611.15920)](https://arxiv.org/abs/2611.15920)：从**规格**而非实现派生语义不变量，agent 用属性测试找 bug。**已被 NeurIPS 2026 收录**（[NeurIPS 页面](https://neurips.cc/virtual/2026/loc/atlanta/171477)）。作者自述局限：PBT 通过≠实现正确，不主张替代人工审核——与 ailang「人只审核」定位兼容。
- 相关：[Semantic Scholar 论文](https://www.semanticscholar.org/paper/507fedcf7ff8c59d5622758a1477cfe4ea23b125)（2026-07）实证：LLM 生成的代码在典型输入正确但常在 spec 定义的边界条件失败——这正是契约存在的理由。

**对 ailang 的落点**：`trust.py` 的义务三态可作为 PBT 属性的派生源：契约→自动派生 property→运行时验证→义务从 ASSUMED 升级为 RUNTIME_CHECK，补齐三态闭环。轻量、可建在任何 coding agent 之上，工程量可控。

## 3. 代码图收益的独立评测与信号消融（P2，观察）

本轮最重要的**方法论警示**类发现：

- [TypeTrace 预注册评测](https://doi.org/10.5281/zenodo.24363177)（2026-11-19）：针对"代码图 MCP 工具宣称 ~63× fewer tokens / 80% token 节省，但其基线往往不是开发者心中的基线"这一问题，做了**预注册**（pre-registered）的 type-resolved call graph 检索评测。方法论本身就值得照抄。
- [Karna](https://doi.org/10.5281/zenodo.19433426)（2026-04）：持久代码知识图，宣称 agent token 消耗 −58%。
- [cgraphy](https://doi.org/10.5281/zenodo.21422934)（2026-07）：**消融研究**——单独量化 contains / calls / imports / inherits 各图信号的 token 收益，回答"哪些图信号值得花 token"。
- [sverklo](https://sverklo.com/research/sverklo-paper-preprint.pdf)：本地优先 MCP 检索（MIT），指出 agent 幻觉函数名的根因是"从训练数据模式生成而非对用户符号图的权威检索"；60 任务评测 + 通道化 RRF（reciprocal rank fusion）。
- CodeGraph 官方 A/B 矩阵文档（[codegraph-ab-matrix.md](https://github.com/colbymchenry/codegraph/blob/main/docs/benchmarks/codegraph-ab-matrix.md)，2026-05-24，v0.9.4）：固定问题、with/without MCP 双跑的实验协议。

**对 ailang 的落点**：
1. A/B 实验扩量时采用**预注册协议**（先公开假设与指标再跑），比 CodeGraph 的随发 A/B 更有说服力——直接强化"反自欺"定位。
2. cgraphy 的消融思路直接回答我们"语义层哪个分区默认给、哪些按需 hydrate"（对应 budget/schema --max-functions 的权重设计）。
3. 行业宣称数字（63×、58%、50%）全部来自厂商自测、基线存疑——发布帖引用时必须注明，并强调 ailang 诚实披露（token +46% 也照报）的差异化。

## 4. 评测方法论：轨迹级评审与成本感知排行（P2）

- [AgentLens](https://aclanthology.org/2026.emnlp-industry.94.pdf)（EMNLP 2026 industry track）：评 agent 的**完整轨迹**（指令遵循、工具使用、自我验证、错误恢复）而非单一 pass/fail；形式验证 + LLM 轨迹评审 + 并排对比；已开源。
- [HAL (Holistic Agent Leaderboard)](https://arxiv.org/abs/2510.11977)（Princeton，Cited by 200）：21730 次 rollouts、9 模型 × 9 基准、约 $40k 成本；关键发现：**9 个基准中 6 个 token 用量与准确率正相关**——"更准≠更省"是行业级现象，正好解释我们"轮次 −29% 但 token +46%"，可在论文/发布帖中引用作佐证。官网 [hal.cs.princeton.edu](https://hal.cs.princeton.edu/)。
- [Artificial Analysis coding agents 排行](https://artificialanalysis.ai/agents/coding-agents)：第三方测真实 SE 任务的成本/token/耗时，是发布后对接评测的候选渠道。

## 5. 混合检索与 agent 记忆（P2，观察）

- [neuralmind](https://github.com/dfrostar/neuralmind/blob/main/docs/wiki/Home.md)（v4.12，2026-10）：语义代码图 + "synapse" 决策记忆层 + MCP server + Claude Code hooks。亮点：①决策检索 hybrid 模式（结构 + 本地 embedding 排序）为默认；②`PreToolUse` hook 在编辑受陈旧 decision 管辖的文件前警告（fail-open）。基准自称 40/40 命中 vs ripgrep 32/40、token 省 31–67×——但作者自测、部分基准仅在 requests/click 上跑过且未复跑，引用需注明。

**红线（沿用 LLMLingua 逻辑）**：embedding 只可作检索排序层，不可替代语义层——有损、不可解释、压缩后无法 hash 独立校验。

## 6. 契约即版本化文件（P2，观察）

- [contract-kit](https://github.com/genaptic/contract-kit)（conkit）：把源码签名（可选含代码草图）捕获为 **git 版本化、机器可查的契约**，给 spec-driven 开发提供硬护栏。

**对 ailang 的落点**：与已知缺口（`FunctionDraft` 与 semantic-layer.json 管道无 contracts/obligations 字段，2026-12-22 核实）互补：与其扩展 JSON schema + 写回机制（产品级大改），不如把契约外置为 repo 内版本化文件（如 `.ailang/contracts/`），改动更小且天然获得 git 审计轨迹。**两条路线需做一次决策对比后再定。**

---

## 7. 本轮引擎故障记录（方法论存档）

| 引擎 | 结果 |
|---|---|
| tavily | 两轮 multi_search 均瞬态失败（fetch failed） |
| searxng | advanced_search 30s 超时 |
| ddg | advanced_search 30s 超时 |
| you | 瞬态失败（fetch failed），自动回落 exa |
| agy | 未安装 Antigravity CLI，自动回落 exa |
| bing | 可用但命中偏泛（中文科普向），需配合英文精确查询 |
| anysearch | 可用，本轮主力补充引擎（Spec Kit / HAL / AgentLens 均由此路拿到） |
| exa | 全程可用，research 与兜底均靠它；但单独使用时每路仅 2 来源 |

**教训**：exa 单引擎时 research 结果量过低（2 来源）；遇到引擎失败应先用 `free_search_test` 体检可用引擎，再用 `advanced_search` 指定 anysearch/bing 补搜。

---

## 8. 更新后的建议路线（合并 2026-12-20 报告的 P0 项）

1. **P0**（不变）：一致性守护升级、预算视图、NiceGUI、LSP 薄适配层、Agent Skill 包。
2. **P1 新增**：`verify` 端点 + CI 门禁（§1）；Spec-Driven PBT 属性派生（§2）。
3. **P1（A/B 扩量方法论）**：预注册协议（§3）+ 轨迹级评测指标（§4），替代"只看通过率+token"。
4. **P2 观察**：contract-as-code 与 schema 扩展两路线对比决策（§6）；hybrid 检索排序增强（§5，守红线）。
5. **发布纪律**：引用任何外部 token 节省数字必须注明厂商自测与基线问题（§3）；ailang 自身数字照实报（含 token +46%）。
