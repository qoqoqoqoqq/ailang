# ailang 开源生态借鉴价值调研（2026-12-20）

> 由 8 个并行调研 agent 完成，覆盖：①语义层与代码知识图谱 ②契约验证与可信机制 ③LSP 与编辑器接口 ④Agent Skill / MCP 生态 ⑤token 优化与上下文工程 ⑥Web UI 与可视化 ⑦社区治理与开源发布 ⑧多语言解析生态。
>
> **数据口径**：star / 许可证 / 活跃度均取自 GitHub REST API 或官网（2026-12-20 快照），会随时间变化；所有外部内容按不可信数据处理，仅作事实引用；查不到的一律标注，未编造。star 仅表社区规模，不作质量背书。

---

## 0. 一页纸结论（按落地优先级）

| 优先级 | 项目 | 定位 | 对 ailang 的价值 |
|---|---|---|---|
| P0 立即 | [tree-sitter](https://github.com/tree-sitter/tree-sitter) + grammars | 直接用 | 已在用；深化错误恢复 + 声明式 query，把 effect 规则外置 |
| P0 立即 | [Aider repo map](https://github.com/Aider-AI/aider) | 借鉴架构 | 「任务相关性 × token 预算」动态视图，直击 token +46% 痛点 |
| P0 立即 | [NiceGUI](https://github.com/zauberzeug/nicegui) | 直接用 | 纯 Python Web UI，直接挂现有 FastAPI 内核，零逻辑分叉 |
| P0 立即 | [pygls](https://github.com/openlawlibrary/pygls) | 直接用 | Python LSP 框架，薄适配层转发到 HTTP 内核 |
| P0 立即 | [agentskills 规范](https://github.com/agentskills/agentskills) | 直接用规范 | 标准 Agent Skill 包做法（SKILL.md + 渐进披露） |
| P1 借鉴 | [CodeGraph](https://github.com/colbymchenry/codegraph) | 竞品 + 架构 | 验证核心假设；watcher + hash 对账 + 陈旧提示借鉴到一致性守护 |
| P1 借鉴 | [Onus ledger](https://onus-lang.org/concepts/ledger/) / [daiyanze/Onus](https://github.com/daiyanze/Onus) | 架构 + 门禁 | 义务三态字段设计、开工前锁验收检查、exit code 分级 |
| P1 借鉴 | [Repomix](https://github.com/yamadashy/repomix) | 直接用 + 格式 | 稳定 XML schema + 三级 inclusion + token 预算守卫 |
| P1 借鉴 | [SCIP](https://github.com/scip-code/scip) | 架构 / 可选导出 | 跨语言稳定 symbol ID，语义演化历史锚点 |
| P1 借鉴 | [SARIF](https://docs.oasis-open.org/sarif/sarif/v2.1.0/sarif-v2.1.0.html) | 标准对齐 | 诊断码对齐 SARIF 子集，复用现成查看器 |
| P1 借鉴 | [Evidently](https://github.com/evidentlyai/evidently) | 架构 | 漂移 Report / Test Suite / 监控 UI 三层结构 |
| P2 发布 | [hub-mirror-action](https://github.com/Yikun/hub-mirror-action) | 直接用 | GitHub→Gitee 双仓镜像 |
| P2 发布 | [OpenSSF Scorecard](https://github.com/ossf/scorecard) | 直接用 | 治理体检 + badge，反推缺失治理文件 |
| 红线 | [Serena](https://github.com/oraios/serena) 应用主体 | **不可复制** | GPL-3.0 会传染 MIT；仅 SolidLSP（MIT）可复用，或经 MCP 黑盒集成 |
| 红线 | [LLMLingua](https://github.com/microsoft/LLMLingua) | **限定用途** | 有损压缩会破坏义务三态与 hash 校验，只压原始源码/历史对话，绝不压语义层 |

---

## 1. 语义层与代码知识图谱

**直接复用级**：
- [tree-sitter](https://github.com/tree-sitter/tree-sitter)（★27,810，MIT，当日 push）：增量解析、错误恢复、纯 C11 运行时。已用于 `multilang.py`；建议把硬编码 effect 规则下沉为 S-expression query，错误恢复特性能让半写状态代码照样出骨架，对漂移检测关键。风险：CST 无类型/控制流语义，grammar 版本需固定。
- [ast-grep](https://github.com/ast-grep/ast-grep)（★17,148，MIT）：基于 tree-sitter 的结构搜索/lint/重写，YAML 规则。建议把 `network effect`、异常识别等规则外置为可测规则文件；其 pretty error 格式可升级结构化诊断。代价：Rust 二进制，Python 集成走子进程。
- [Serena](https://github.com/oraios/serena)（★32,392，分组件许可）：符号级语义检索的最强参照系；**仅 SolidLSP（MIT）可安全复用，应用主体 GPL-3.0 是红线**。

**架构借鉴级**：
- [aider](https://github.com/Aider-AI/aider)（★50,541，Apache-2.0）：repo map 用 PageRank + personalization + token 预算二分；证明「骨架+签名是高价值输入」，但命名启发式权重应替换为 ailang 语义字段。
- [CodeGraph](https://github.com/colbymchenry/codegraph)（★80,517，MIT）：最贴近的竞品，tree-sitter + SQLite + MCP，自带基准（工具调用 2 vs 28、处理 token −41~84%，但诚实披露驻留上下文 +80% 作者自测）。其 watcher + 连接时 hash 对账 + 陈旧提示三层机制是 `ConsistencyGuard` 的工程化参照。**差异点必须守住**：契约三态、约束解码、不确定性量化是它没有的。

**框架/标准级**：[SCIP](https://github.com/scip-code/scip)（★939，Apache-2.0）+ [LSP 规范](https://github.com/microsoft/language-server-protocol)（★13,117，CC-BY-4.0）；[CodeQL](https://github.com/github/codeql)（★10,538，仓库 MIT 但 CLI 受条款约束）与 [Semgrep](https://github.com/semgrep/semgrep)（★18,391，LGPL-2.1）受益有限，仅架构参照。注：Sourcegraph 主仓 API 404，勿引用。

## 2. 契约验证与可信机制

**核心结论**：最有用的是一个语言设计原型 + 一个门禁工具 + 一个空洞检测算法，而非把 Dafny/Lean 直接嵌进来。

- [Onus（语言）](https://github.com/JamesRandall/onus)（★0，MIT）：义务 ledger 的 proved / checked / assumed 三态、assume 必须带理由、审查对象是接口而非 body；官网自曝 soundness bug 是空洞契约报警的绝佳案例。**概念可搬，工程不可搬**（独立语言 + Z3）。
- [daiyanze/Onus](https://github.com/daiyanze/Onus)（★0，MIT）：开工前锁验收检查且要求当前必须失败，脚本判定 pass/fail/tamper/blocked（exit code 0/1/2/3），篡改检测。可在 FastAPI 内核加 `verify` 端点复刻协议。其 Haiku 14/14、$0.05–0.06/次的实验是「辅助弱模型」的关键外部证据，但作者承认尚无证据证明比普通 prompt 更好。
- [Dafny](https://github.com/dafny-lang/dafny)（★3.8k，MIT）：`dafny audit` 列出所有削弱可靠性的来源（axiom / verify false / extern / assume / decreases * 等），清单几乎可逐条映射为诊断码；`generate-tests` 从反例推断输入。
- [vacuity](https://github.com/KyleClouthier/vacuity)（★2，Apache-2.0）：一条查询判定 postcondition 空洞（返回值 havoc），Lean 机器检查；计数对账 `found = covered + skipped(unprobeable)`，缺失 probe 报 unknown 而非 pass。`VACUOUS_CONTRACT` 的直接算法来源。
- [AlphaVerus](https://github.com/cmu-l3/alphaverus)（★37，**无 LICENSE**）：验证反馈驱动树搜索修复 + 反 reward hacking 过滤（规格与程序对齐检查）；**仓库无许可 + 需 SGLang + Verus，仅借 Filter 阶段设计**。
- [Calor](https://github.com/juanmicrosoft/calor)（★7，Apache-2.0）：effect row + 工具持有的稳定 ID（`.calor/ids.json`）+ 19 个 MCP/LSP 工具 + opt-in 遥测 schema，与 `telemetry.py` 对标；9/9 vs 4/9 优势由作者自限于 fixture 场景，不可外推。
- [Boogie](https://github.com/boogie-org/boogie) / [Z3](https://github.com/Z3Prover/z3)（均 MIT）：仅在把契约降级为一阶逻辑片段时引入；`unsat/unknown` 必须区分，不可把 unknown 当已证明。
- [Tau Ceti](https://github.com/TauCetiProject/TauCeti)（★409，Apache-2.0）：证明正确 ≠ 陈述正确；对抗式语义评审 + CI 无 sorry 双通道，规模化的流程参照。

## 3. LSP 与编辑器接口

- [LSP 3.17 规范](https://github.com/microsoft/language-server-protocol)（★13,117，CC-BY-4.0）：`Diagnostic`（range/severity/code/codeDescription/source/tags/data）可直接承载诊断码与三态；`data` 字段在 publishDiagnostics 与 codeAction 间保留，是诊断→修复的桥；能力协商适合三入口按入口裁剪。**必读标准，对齐 3.17 不自造**。
- [pygls](https://github.com/openlawlibrary/pygls)（★820，Apache-2.0，Python）：最贴合技术栈的 LSP 框架，薄适配层 `@server.feature` 注册后转发到 HTTP 内核；落地前需读源码确认 diagnostics/codeAction 封装（文档专页 404 未核实）。
- [vscode-languageserver-node](https://github.com/microsoft/vscode-languageserver-node)（★1,805，MIT）：client/server 分离架构参照；[rust-analyzer](https://github.com/rust-lang/rust-analyzer)（★17,113，Apache-2.0）：生产级 LSP 的增量更新/诊断刷新参照。
- [Semgrep](https://github.com/semgrep/semgrep) 的「一模多前端」（本地 server + MCP + Claude Code/Cursor plugin）与 ailang 三入口共用内核高度同构，是产品化参照。

**落地要点**：诊断码映射到 `Diagnostic.code`，`source=ailang`，severity 对应义务三态；修复以 codeAction + WorkspaceEdit 返回，宽松模式 `needsConfirmation=true` 对应人工审核；漂移用 publishDiagnostics 主动推送。

## 4. Agent Skill / MCP 生态

- [agentskills/agentskills](https://github.com/agentskills/agentskills)（★28,281，代码 Apache-2.0）+ [anthropics/skills](https://github.com/anthropics/skills)（★210,049）：SKILL.md 规范（YAML frontmatter name/description + 正文指令 + 可选 scripts/references/assets），三阶段渐进披露（Discovery→Activation→Execution）；best practices 建议 <500 行、从真实任务提炼、写 gotchas、给默认值、校验循环。直接指导 P1 Agent Skill 包。
- [modelcontextprotocol/servers](https://github.com/modelcontextprotocol/servers)（★93,021）：MCP 参考实现 + 双传输（stdio / Streamable HTTP）。在 FastAPI 内核外套薄 stdio MCP 层，工具加 readOnlyHint/destructiveHint 注解，业务逻辑零分叉。
- [Helweg/open-codebase-index](https://github.com/Helweg/open-codebase-index)（★243，MIT）：tree-sitter + 本地 embedding（Ollama）+ 调用图 + stdio MCP；`codebase_context` 低 token 证据包与本地弱模型定位契合。
- [elastic/semantic-code-search-mcp-server](https://github.com/elastic/semantic-code-search-mcp-server)（★14）：企业级架构参照（需 Elasticsearch），反衬轻量内核差异化。
- [cmillstead/codesight-mcp](https://github.com/cmillstead/codesight-mcp)（★2，MIT）：安全设计参照——不可伪造边界标记 `<<<UNTRUSTED_CODE_{random}>>>`、secret redaction、trust 注解、allowed roots，防源码/语义文本里的 prompt injection。

## 5. token 优化与上下文工程

**ailang 痛点基线**：语义层让探索轮次 −29%，但 token +46%（3530 vs 2424）——「轮次少 ≠ token 省」。

- [Aider repo map](https://github.com/Aider-AI/aider)（★50,541）：tree-sitter 符号抽取 → 依赖图 → PageRank + personalization（任务符号加权）→ token 预算二分 → `grep_ast.TreeContext` 紧凑渲染；缓存按 mtime 失效。**最值得借鉴的排名+预算算法，但权重必须换成语义字段**（effect 类型、义务状态、查询命中），不能照搬命名启发式。
- [Repomix](https://github.com/yamadashy/repomix)（★30,027，MIT）：XML（默认）/Markdown/JSON/Plain 四种格式，`--compress` 约省 70% token，三级 inclusion（full / compressed / directoryStructureOnly），`--token-budget` CI 守卫，Secretlint。**给语义层输出定义稳定 XML schema 的参照；但绝不让 Repomix 压缩语义层**（会删掉 AI 维护的契约/effect 标注）。
- [Serena](https://github.com/oraios/serena)：符号级 retrieve/replace 比行号搜索更 token-efficient 的架构参照（GPL 红线同上）。
- [LLMLingua](https://github.com/microsoft/LLMLingua)（★7,107，MIT）：分段压缩标签 `<llmlingua, compress=False>` 保护关键段；**有损不可解释，只压原始源码/历史对话，绝不压语义层**（压缩后无法 hash 独立校验）。
- [GitIngest](https://github.com/coderamp-labs/gitingest)（★16,386，MIT）：repo→prompt 基线工具，作 A/B 实验的「无语义层」对照语境，替换易泄漏的手写描述（B4/BC 反泄漏教训）。
- 小项目点子（勿当依赖）：[Codemaps](https://github.com/promptsterhq/codemaps)（Guardrails/Risk 透镜）、[context-condenser](https://github.com/david-spies/context-condenser)（Skeleton→按需 hydrate）、[codebones](https://github.com/creynir/codebones)（token 预算优雅降级）。

## 6. Web UI 与可视化

- [NiceGUI](https://github.com/zauberzeug/nicegui)（★16,416，MIT，当日 push）：纯 Python 写浏览器 UI（底层 FastAPI + Vue/Quasar），官方有 [custom FastAPI 集成示例](https://github.com/zauberzeug/nicegui/tree/main/examples/fastapi)，直接挂现有内核，零逻辑分叉。**首选**。
- [Evidently](https://github.com/evidentlyai/evidently)（★8,166，Apache-2.0）：Report → Test Suite → 监控 UI 三层结构，借鉴到漂移可视化；只借架构不引库（其数值漂移算法不适用代码语义）。
- [SARIF 2.1.0](https://docs.oasis-open.org/sarif/sarif/v2.1.0/sarif-v2.1.0.html)（OASIS 标准）+ [sarif-web-component](https://github.com/microsoft/sarif-web-component)（★111，MIT）：诊断码对齐 SARIF 子集（ruleId/level/physicalLocation/baseline），复用现成查看器与 GitHub Code Scanning；扩展字段放 propertyBag。
- [xyflow](https://github.com/xyflow/xyflow)（★39,446，MIT）：交互式节点图（React Flow），成熟后画依赖图；MVP 用 [mermaid](https://github.com/mermaid-js/mermaid)（★91,596，MIT，文本即图，LLM 可直接生成）降本。
- [dependency-cruiser](https://github.com/sverweij/dependency-cruiser)（★7,548，MIT）：规则校验 + 可视化 + CI 闭环参照；[Langfuse](https://github.com/langfuse/langfuse)（★38,847，NOASSERTION）仅竞品参照，许可不符不引入。

## 7. 社区治理与开源发布

- [hub-mirror-action](https://github.com/Yikun/hub-mirror-action)（★712，MIT）：GitHub→Gitee 双仓镜像，配 `static_list` 单仓 + SSH key/token secrets，`force_update` 保持 false；只同步代码不同步 issue/star。
- [OpenSSF Scorecard](https://github.com/ossf/scorecard)（★5,948，Apache-2.0）+ Action：18 项健康度检查 + badge，反推缺失的 Security-Policy / CONTRIBUTING 等治理文件；其治理文件目录可作模板。
- [reuse-tool](https://github.com/fsfe/reuse-tool)（★602）：每文件 SPDX 头 + LICENSES/ 目录，机器可读许可；工具自身 GPL-3.0 不传染被检查项目。
- [actions/stale](https://github.com/actions/stale)（★1,745，MIT）：豁免 `help wanted`/`good first issue` 标签，自动清理陈旧 issue；先 `debug-only:true` 干跑。
- [all-contributors/app](https://github.com/all-contributors/app)（★644，MIT）：认可审核/文档/实验等非代码贡献，契合「人只审核」定位；[Contributor Covenant](https://github.com/EthicalSource/contributor_covenant)（★2,296，CC-BY 类）作行为准则模板，需按条款署名。

## 8. 多语言解析生态

- [tree-sitter](https://github.com/tree-sitter/tree-sitter)（★27.8k，MIT）+ [py-tree-sitter](https://github.com/tree-sitter/py-tree-sitter)（★1.5k，MIT）+ [tree-sitter-c](https://github.com/tree-sitter/tree-sitter-c)（★400）/ [tree-sitter-cpp](https://github.com/tree-sitter/tree-sitter-cpp)（★472）：**C 已在本轮加入 `multilang.py`**；C++ 模板/宏/重载需单独测试。增量解析可把粗粒度 hash 漂移升级为「受影响函数集合」精确定位。
- [SCIP](https://github.com/scip-code/scip)（★939，Apache-2.0）+ [scip-clang](https://github.com/sourcegraph/scip-clang)（★109，Apache-2.0，Beta）：稳定 symbol ID 设计启发跨语言 IR 与语义演化历史；scip-clang 需编译数据库 + 2GB 内存/核，与「外挂轻量」冲突，只做可选重精度档。
- [ast-grep](https://github.com/ast-grep/ast-grep)（★17.1k，MIT）：模式即代码的查询语法 + YAML 规则，补一致性守护的「定位层」（hash 报警后定位具体函数/调用点）。
- [LLVM IR](https://github.com/llvm/llvm-project)（★41.9k）/ [clangd](https://github.com/clangd/clangd)（★2.4k）：灯塔型参照——IR 三形态等价 + verifier 自检启发跨语言 IR 的 well-formedness 校验；明确不做编译优化 IR。

---

## 9. 汇总：给 ailang 的 10 条可执行建议（按优先级）

1. **P0 一致性守护升级**：借鉴 CodeGraph 三层机制 + ast-grep 定位层，把 `observed_source_hash` 粗粒度哨兵升级为「逐文件 hash 对账 + 受影响函数定位 + 显式陈旧信号」，这是差异点，值得工程化。
2. **P0 预算视图端点**：借鉴 Aider 的图排名 + personalization + token 预算二分（权重换成语义字段），给 `server.py` 加按 `max_tokens` 收缩的紧凑 map，直击 token +46% 痛点。
3. **P0 Web UI 定 NiceGUI**：直接挂 FastAPI 内核，零逻辑分叉；诊断码先对齐 SARIF 子集；MVP 图用 mermaid。
4. **P0 LSP 薄适配层**：pygls 注册方法后转发到 HTTP 内核；诊断码映射 `Diagnostic`，codeAction 的 `needsConfirmation` 对应人工审核模式。
5. **P0 Agent Skill 包**：按 agentskills 规范写 SKILL.md，description 写具体触发词，schema/诊断码表放 references/，解析脚本放 scripts/，用 gotchas 写易错规则。
6. **P1 契约可信机制补强**：`trust.py` ledger 输出 `{状态,理由,位置,验证器,上次验证环境与时间}`；`VACUOUS_CONTRACT` 加两级判定（廉价启发式 + 返回值 havoc）与 checked/skipped/unknown 对账；修复闭环加「反作弊过滤」（检查契约是否被放宽）。
7. **P1 语义层输出稳定 schema**：借鉴 Repomix 的 XML + 三级 inclusion，定义 `<ailang_context>` 分区（file_summary/skeleton/contracts/effects/obligations），骨架默认给、实现按需 hydrate；语义层绝不交给有损压缩。
8. **P1 跨语言稳定 symbol ID**：借鉴 SCIP 定义 `symbol:role` 标识，作为语义演化历史锚点，区分「重命名/移动」与「真语义漂移」。
9. **P2 发布流水线**：hub-mirror-action 双发 + Scorecard badge + 每文件 SPDX 头 + 5 个 help wanted issue（打豁免标签）+ actions/stale 干跑。
10. **验收纪律**：所有借鉴证据（CodeGraph 基准、Onus Haiku 14/14、Calor 9/9）都是特定任务/作者自测，不能替代 ailang 自己的 A/B 验证；继续固定变量、换模型重测、反泄漏审计。

## 10. 红线与不确定性

- **Serena 应用主体 GPL-3.0**：ailang 用 MITNC-1.0（非 OSI 认证），绝不可复制 GPL 代码，仅 SolidLSP（MIT）可复用或经 MCP 黑盒集成。
- **LLMLingua 有损压缩**：破坏义务三态与 hash 独立校验，绝不压语义层本体。
- **AlphaVerus 无 LICENSE**：不能用代码，仅借 Filter 阶段设计。
- **Langfuse NOASSERTION**：非纯开源许可，不引入。
- **Sourcegraph 主仓 API 404**：仅引用其孵化的 SCIP 协议，不引用主产品。
- **同名项目混淆**：Onus 有两个完全不同的项目（语言原型 vs 门禁工具）；codegraph 有多个同名仓库，本报告指 `colbymchenry/codegraph`。
- **活跃度下降**：aider（约 7 个月未推）、Evidently（约 3 个月未推）、hub-mirror-action（约半年）需评估长期维护连续性；低 star ≠ 无实现（Onus 0 star 但有 release）。
- **未找到**：专门面向「AI 语义层 / AI 读写语言」的成熟 LSP 项目、专门做「代码语义层漂移可视化」的现成工具——这两处是 ailang 的空白也是机会。
