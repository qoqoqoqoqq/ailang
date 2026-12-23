# ailang 未来更新路线图

> 本文件把 [开源生态调研](research/2026-12-20-oss-landscape.md) 查到的有用技术纳入迭代计划。调研数据为 2026-12-20 快照；所有外部项目的「有效性证据」均为作者自测或特定任务，**不能替代 ailang 自己的 A/B 验证**（见文末验收纪律）。

## 当前基线（第一版实验版）

- 12 个功能模块 + unified HTTP kernel（FastAPI）+ 5 种宿主语言解析（Python/TS/Rust/Go/C）。
- 语义层持久化已落地：`.ailang/semantic-layer.json`（权威）+ `.md`（人审核视图）；`ailang-init` 支持现有项目冷启动，`/api/parse` 的 `persist` 可落盘，服务重启后 query 仍可用。（2026-12-20）
- 三入口共用内核已定架构：本地 Web 应用 / Agent Skill 包 / 编辑器接口。
- 全量测试 329 passed。核心假设「语义层让 agent 更快/更准」仅初步正向证据，未经真实长期代码库完整验证。
- 一致性守护已从粗粒度 hash 哨兵升级为逐文件账本对账（见下方 P0 完成项）；全量测试 341 passed。（2026-12-20）
- P0 三项全部完成，全量测试 378 passed。（2026-12-20）
- **P1 级六项全部完成并接入内核**（契约账本/稳定 symbol ID/漂移可视化/effect 规则外置/MCP 工具层/skeleton+hydrate），新增 5 个 HTTP 端点 + `ailang-mcp` console script；全量测试 480+ passed。（2026-12-20）

## 迭代原则（三条不变）

1. **三入口共用 HTTP 内核**：任何新入口只做协议适配，业务逻辑零分叉。
2. **不臆测语义**：骨架只出源码可客观推导的事实；契约/effect 的 AI 补全走独立可插拔层。
3. **诚实汇报**：外部证据标注来源与局限，pytest 全绿 ≠ 语义层有效，A/B 要固定变量 + 换模型重测 + 反泄漏审计。

---

## 第一版实验版完善（P1 · 当前进行中）

这三件是第一版的收尾，做完才算"三入口都可用 MVP + 挂载真实代码库"。技术选型来自调研第 3/4/6 节。

| 任务 | 采纳技术 | 来源 | 落地方式 |
|---|---|---|---|
| 本地 Web UI | [NiceGUI](https://github.com/zauberzeug/nicegui)（16k★/MIT） | 调研 §6 | 纯 Python UI 直接挂现有 FastAPI 实例（官方 custom FastAPI 示例），零逻辑分叉；查看/诊断/漂移可视化，MVP 图用 [mermaid](https://github.com/mermaid-js/mermaid) 文本图 |
| Agent Skill 包 | [agentskills 规范](https://github.com/agentskills/agentskills)（28k★） | 调研 §4 | 标准 `SKILL.md`（YAML frontmatter name/description + 渐进披露），schema/诊断码表放 `references/`，解析脚本放 `scripts/`，gotchas 段写易错规则，加校验循环 |
| 编辑器接口 | [pygls](https://github.com/openlawlibrary/pygls)（820★/Apache-2.0）+ [LSP 3.17](https://github.com/microsoft/language-server-protocol) | 调研 §3 | LSP 薄适配层：`@server.feature` 注册后转发到 HTTP 内核；诊断码映射 `Diagnostic`，codeAction 的 `needsConfirmation` 对应人工审核模式；对齐 SARIF 子集（ruleId/level/physicalLocation/baseline） |
| 端到端 demo | — | — | ✅ 已完成（2026-12-22）：`examples/END_TO_END_DEMO.md`，三入口真实链路全部实测通过（HTTP 内核 5 端点 / Skill CLI 5 命令 / WebUI 200+渲染 / MCP parse / LSP initialize）。诚实边界：sample_project 极小只验证链路通，不验证 AI 收益 |

---

## 后续迭代（P2 及以后 · 按优先级）

### P0 级（高价值、可立即启动）

| 方向 | 采纳技术 | 来源 | 价值与约束 |
|---|---|---|---|
| 一致性守护升级 ✅ 已完成 | [CodeGraph](https://github.com/colbymchenry/codegraph) 的 watcher + hash 对账 + 陈旧提示；[ast-grep](https://github.com/ast-grep/ast-grep) 的结构化定位 | 调研 §1/§8 | 已把 `observed_source_hash` 粗粒度哨兵升级为「逐文件 `per_file_observed` 账本对账 + 受影响函数定位 + 陈旧信号」。`check()` 新增可选 `per_file_observed`，旧调用完全兼容；诊断带 machine-readable `metadata`（path/observed_hash/recorded_hash/affected_functions/stale_signal）。`/api/check-drift` 与 Web UI 已接入。区分无关文件正常演化不误报。2026-12-20 |
| 预算视图端点 ✅ 已完成 | [Aider repo map](https://github.com/Aider-AI/aider) 的图排名 + personalization + token 预算二分 | 调研 §5 | `src/ailang/budget.py` 实现语义字段打分（effect 权重 / 义务状态 / 查询命中，可解释 reasons）+ 预算内贪心选择（绝不突破预算）+ `POST /api/budget`（query 命中与 `/api/query` 同口径）。不抄命名启发式。2026-12-20 |
| 语义层输出稳定 schema ✅ 已完成 | [Repomix](https://github.com/yamadashy/repomix) 的 XML + 三级 inclusion | 调研 §5 | `src/ailang/schema.py` 实现 `<ailang_context>` 固定五分区（file_summary/skeleton/effects/contracts/obligations）、三级 inclusion、按函数名 `hydrate_function` 展开；骨架默认给、实现体不内联、语义字段无损；`POST /api/schema` 接入。2026-12-20。**2026-12-22 增强**：`render_context` / `POST /api/schema` 新增 `max_functions`（复用 `/api/budget` 语义排名裁剪 top-N，响应附 `total_functions`/`selected_functions`），解决大项目 minimal 仍输出 ~190k token 的问题；已知边界：语义层 JSON 不承载契约/义务，`<contracts>`/`<obligations>` 分区仍为空。 |

### P1 级（借鉴架构 / 补强差异点）✅ 全部完成（2026-12-20）

| 方向 | 采纳技术 | 来源 | 价值与约束 / 落地 |
|---|---|---|---|
| 契约可信机制补强 ✅ | [Onus ledger](https://onus-lang.org/concepts/ledger/) 三态字段、[daiyanze/Onus](https://github.com/daiyanze/Onus) 门禁协议、[vacuity](https://github.com/KyleClouthier/vacuity) 空洞判定 | 调研 §2 | `ledger.py` 输出 `{状态,理由,位置,验证器,上次验证环境}`（checked/skipped/unknown，缺验证环境绝不算 proved）；`VACUOUS_CONTRACT` 两级判定（total/partial）；反作弊 `CONTRACT_WEAKENED` 拦义务降级/删除。`POST /api/ledger` |
| 跨语言稳定 symbol ID ✅ | [SCIP](https://github.com/scip-code/scip) 的 `symbol:role` 格式 | 调研 §8 | `symbols.py` 的 `ailang:<lang>:<path>:<name>:<role>` 锚点，区分重命名/移动/真漂移/增删；重命名用指纹 Jaccard 弱证据（阈值 0.6），未引入 protobuf。`POST /api/symbols` |
| 漂移可视化架构 ✅ | [Evidently](https://github.com/evidentlyai/evidently) 的 Report / Test Suite / 监控 UI 三层 | 调研 §6 | `drift_report.py` 只借结构不引库：Report（逐文件计数/受影响函数/陈旧信号）+ TestSuite（fail_on_any_drift/max_drifts）+ 时间线 Markdown + SARIF 子集。`POST /api/drift-report` |
| effect 规则外置 ✅ | [ast-grep](https://github.com/ast-grep/ast-grep) 的 YAML 规则 | 调研 §1 | `rules/effects.yaml` + `effect_rules.py` 纯标准库解析（无 pyyaml/无子进程），口径与 adapter 对齐，load <50ms。`GET /api/effect-rules`、`POST /api/effect-rules/match` |
| MCP 工具层 ✅ | [modelcontextprotocol/servers](https://github.com/modelcontextprotocol/servers) 双传输 | 调研 §4 | `mcp_server.py` 薄 stdio JSON-RPC 2.0，四工具（parse/query/schema/budget）只读注解，直调内核函数零分叉。`ailang-mcp` console script |
| Skeleton + 按需 hydrate ✅ | [context-condenser](https://github.com/david-spies/context-condenser) / [codebones](https://github.com/creynir/codebones) | 调研 §5 | `schema.py`（P0 三项中先行落地）：骨架作默认上下文，按函数名 hydrate 展开。归并记录于此。`POST /api/schema` |

### P2 级（发布与社区）

| 方向 | 采纳技术 | 来源 |
|---|---|---|
| GitHub + Gitee 双发 | [hub-mirror-action](https://github.com/Yikun/hub-mirror-action)（712★/MIT），`static_list` 单仓镜像，`force_update` 保持 false | 调研 §7 |
| 治理体检 | [OpenSSF Scorecard](https://github.com/ossf/scorecard)（5948★）badge + 补齐 Security-Policy / CONTRIBUTING | 调研 §7 |
| 许可合规 | [reuse-tool](https://github.com/fsfe/reuse-tool)（602★）每文件 SPDX 头 | 调研 §7 |
| issue 管理 | [actions/stale](https://github.com/actions/stale)（1745★）豁免 `help wanted`/`good first issue` | 调研 §7 |
| 贡献者认可 | [all-contributors](https://github.com/all-contributors/app)（644★）+ [Contributor Covenant](https://github.com/EthicalSource/contributor_covenant) | 调研 §7 |

### P3 级（多人 / 多 AI 协同，2026-12-23 立项）

目标：让多人、多 AI 在同一个长期演化代码库上共享**只读语义服务**与**提交前语义门禁**，同时把「源码+Git」保留为唯一真相源。远程 MCP 只承担语义查询与漂移报告，**不承担代码提交、合并或语义层并发写入**（多人协作的提交/PR 留给 Git 托管平台；DSH 侧已有 `mcp-manager`、Forge worktree/change-request 与 LiveShare 等专门机制，不重复造轮子）。

| 方向 | 落地要点 | 约束与验收 |
|---|---|---|
| 远程共享语义服务 + Streamable HTTP MCP | 给 `ailang-mcp` 增加 Streamable HTTP 传输并复用内核缓存；DSH 侧用 config-only MCP bundle（`@deepseek-ai/dsh-mcp-client`）挂载，不放开写工具 | 当前 `_CACHE` 是进程内单字典、`_resolve_draft` 会猜「最近一次解析项目」，共享服务必须按 `repo@commit` 隔离命名空间并加鉴权，禁止歧义回退；业务逻辑零分叉 |
| 提交前漂移门禁 | 把 `check-drift` / `drift-report` 接进 CI/PR：源码与 `.ailang/semantic-layer.json` 不一致则阻塞，输出 SARIF 子集 | 门禁只报告与拦截，不自动改语义层或提交；保留逐文件 `per_file_observed` 对账以区分正常演化 |
| 共享设计决策历史（可选） | `history.EvolutionHistory` 落盘为可 diff 文件并经 PR 审核，补 HTTP/MCP 只读查询 | 不做远程自动合并；`DecisionRecord` 目前仅内存态，无 HTTP 端点，需先解决持久化与并发审核 |

### 明确不做 / 红线

| 项目 | 原因 | 处理方式 |
|---|---|---|
| [Serena](https://github.com/oraios/serena) 应用主体 | GPL-3.0 传染性强，且 ailang 自身非 OSI 认证协议，混入污染更难解释 | 只复用 SolidLSP（MIT）或经 MCP 黑盒集成，绝不复制代码 |
| [LLMLingua](https://github.com/microsoft/LLMLingua) 压缩语义层 | 有损、破坏义务三态与 hash 独立校验 | 只压原始源码/历史对话，绝不压语义层本体 |
| [AlphaVerus](https://github.com/cmu-l3/alphaverus) 代码 | 仓库无 LICENSE | 仅借 Filter 阶段设计思路 |
| [Langfuse](https://github.com/langfuse/langfuse) | NOASSERTION 非纯开源许可 | 仅竞品参照，不引入 |
| C 作为公共底座 | 高层语义转 C 丢失；FFI 支持≠语义互通；与「不另起炉灶」冲突 | C 只作宿主语言，底座是 `SemanticIR` |
| [LLVM IR](https://github.com/llvm/llvm-project) / [scip-clang](https://github.com/sourcegraph/scip-clang) 默认路径 | 过重、需编译数据库，与外挂轻量定位冲突 | 仅作架构参照 / 可选重精度档 |
| 远程 MCP 服务器代做提交/合并/语义层并发写 | 源码+Git 是唯一真相源，`.ailang/` 是派生草稿；`SemanticLayerStore.save()` 整份覆盖无锁无 CAS，并发写会静默丢更新 | 提交/PR 留给 Git 托管平台；MCP 仅只读语义查询 + 漂移报告/门禁 |

---

## 验收纪律

1. **外部证据不当结论**：CodeGraph 基准、Onus Haiku 14/14、Calor 9/9 都是作者自测或特定任务，不能替代 ailang 自己的 A/B。
2. **A/B 三原则**：固定变量、换模型重测、反泄漏审计（B4/BC 教训：对照语境泄漏会造 18/20 假象）。
3. **诚实 framing**：pytest 全绿只证明模块行为正确，不证明语义层让 AI 更准更快；小项目无腐烂 ≠ 问题不存在。
4. **每个入口都能挂载真实代码库**：三入口 MVP 必须端到端可用，不接受"只有骨架"的占位实现。
