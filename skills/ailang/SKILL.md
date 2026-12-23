---
name: ailang
license: MITNC-1.0
compatibility: Requires the ailang kernel running locally (HTTP, default http://127.0.0.1:8765) and Python 3.10+ for the stdlib-only CLI wrapper.
metadata:
  version: "0.9.0"
  locale: zh-CN-platform-adapted
description: "给 AI 用的代码语义地图与维护流程：函数签名、调用关系、副作用，支持 Python/TS/Rust/Go/C。要看懂或改动已有项目的代码时先用它摸底——不管用户怎么说：看不懂想弄明白（这个函数是干嘛的、这段代码什么意思、梳理结构、谁调用了 X）、嫌慢想提速、结果不对或有 bug 要修、加功能或加缓存、想优化改进、重做、你看着办——查谁会受影响、有无现成函数可复用、哪些有副作用；熟悉的项目和小改动也一样。也用于按预算出函数地图、语义层 drift 对账。🔴 带 .ailang/ 的项目改完代码必须刷新语义层。不要用于：纯文案/README、纯格式改写、只改一个值、根因与位置已明确的局部修复、已批准计划的执行阶段、纯图片/CSS 类提速、带宽等基础设施类提速、代码质量点评、从零新建、安全审计主任务（→security-audit）。内核是否在线先跑 status，几秒即知。"
---

# ailang 语义层技能

AI 作为第一读者：用结构化语义（而非通读源码）快速定位和理解代码。

> **语言说明**：本技能为中文平台适配版（locale: zh-CN-platform-adapted）：正文指令为简体中文，命令、代码、API 路径、诊断码保留英文原样；description 为纯中文（v7 起，DSH 技能目录 500 字符截断内可见全部触发词与反例）。

## 何时使用

- **在陌生模块或大型项目中实现、修改、派发代码变更之前**：先用语义层摸清目标模块（budget / 限额 schema），把精确的函数路径交给实现子代理——不要用盲目 grep 替代。
- **用户只说需求和愿望、不提技术词（许愿式编程）**：如「太慢了帮我弄快」「加个缓存」「重做这块」「我不懂代码你看着办」。只要任务涉及看懂或改动已有项目的代码（查询某个函数、理解一段代码、梳理结构都算），先摸底再动手，不依赖用户说出专业术语。
- **执行类技能（如 subagent-driven-development）已加载时**：每个任务的调查阶段仍然使用本技能。
- **对被追踪模块改动代码之后**：刷新语义快照（check-drift / drift-report），防止语义层腐烂。
- 接手陌生代码库，需要函数 / 依赖 / 副作用的结构化地图（单文件内的跨函数调用图调查也算）
- 按依赖或副作用查询：「谁调用了 X」「哪些函数有网络副作用」
- 检查 AI 维护的语义层是否落后于源码（drift / 漂移）；仅对已建立语义层的模块
- 把 ailang 的结构化诊断转成修复动作
- 对比两版符号，分类为 renamed / moved / drifted / added / removed（用 `symbols`）
- 查看外置效果规则，或按调用名推断效果类别（用 `effect-rules`）
- 生成漂移时间线 / SARIF 报告 / 可复现断言（用 `drift-report`，比 `check-drift` 更完整）
- 契约变更后做信任对账，防止「修复」悄悄削弱契约（用 `ledger`）
- **在大代码库上控制上下文**：先拿按 token 预算裁剪的函数地图（`budget`）或最小 XML 骨架，只展开真正需要的函数（`schema --hydrate`）。不要倾倒完整语义层——实验实测全量层多耗 ~46% token 且无准确率收益。

## 前置条件

ailang 内核必须已启动（默认 `http://127.0.0.1:8765`）：
```bash
ailang-server --host 127.0.0.1 --port 8765
```
用环境变量 `AILANG_KERNEL_URL` 覆盖内核地址。

**任何其他命令之前，先确认内核可达**：
```bash
python scripts/ailang.py status   # 期望输出 {"status": "ok", ...}
```

### 故障排查

- `cannot reach ... start it with ailang-server` → 按上面的命令启动内核，或修正指向错误主机/端口的 `AILANG_KERNEL_URL`。
- `parse` Windows 路径时返回 HTTP `400 not a directory: ...` → 路径风格不匹配。CLI 默认把 `C:\foo` 转成 `/mnt/c/foo`（面向 WSL 内核）。若内核原生跑在 Windows 上，设 `AILANG_KERNEL_PATH_STYLE=windows` 关闭转换。
- 端口被占用 → 换端口，例如 `ailang-server --port 8766`，并设 `AILANG_KERNEL_URL=http://127.0.0.1:8766`。

### 其他入口（同一内核，逻辑不分叉）

HTTP 内核有三个适配器；本技能是 Agent-Skill 适配器。按场景选择：
- **DSH 原生工具 `ailang`**（本插件常驻注册，无需先加载本技能）：`action=status / budget / query / schema / parse`，直接调用同一 HTTP 内核；`budget` 输出内联 `text` 签名与 `query_hit` 分层，省去 shell 调 CLI 且避免「只给位置」导致反复读文件。日常看懂/定位代码优先用它；本技能负责漂移、账本、诊断等完整流程。
- **MCP 客户端**（客户端支持 MCP 时优先——免去 shell 调 CLI 的开销）：`ailang-mcp` 是 stdio JSON-RPC 2.0 服务，暴露四个只读工具 `parse / query / schema / budget`。配置客户端启动 `ailang-mcp` 并直接调用这些工具。
- **本地 Web UI**：`ailang-server --ui` 然后打开 `http://127.0.0.1:8765/gui/`，解析项目并查看函数表 / 漂移面板 / 账本面板。
- **编辑器 LSP**：`ailang-lsp`（stdio），悬停显示语义骨架。

注意：`contracts` / `obligations` **不通过** HTTP 内核或 MCP 提供——语义层 JSON 不携带它们。契约逻辑用 `ledger`（第 9 步）或 Python 库 API（见「能力边界」）。`ContractEnricher`（基于 LLM 的契约补全）是未实现的扩展点。

## 工作流

1. **解析项目**（一次性）：
   ```bash
   python scripts/ailang.py parse /absolute/path/to/project
   ```
   得到函数清单（含参数、依赖边、副作用提示）。多语言项目按文件扩展名自动分发。
   `C:\repo\app` 这类 Windows 路径会自动转成 `/mnt/c/repo/app` 供 WSL 内核使用（见故障排查）。

2. **按预算读语义层（大项目默认做法）。** 不要把全量语义层倒进上下文——实验实测比裸符号表多耗 ~46% token 且无准确率收益。用两个排名/裁剪工具：
   ```bash
   # (a) 排名紧凑地图：只取预算内价值最高的函数
   python scripts/ailang.py budget --budget 800 --query '{"field":"effects","op":"contains","value":"network"}'
   # (b) 稳定 XML 骨架：大项目必须限额（--max-functions），或按需展开单个函数
   python scripts/ailang.py schema --inclusion minimal --max-functions 40   # 限额骨架
   python scripts/ailang.py schema --hydrate <function_name>      # 按需展开一个函数
   ```
   纪律：
   - **大项目（数百函数）：只用 `budget`，或 `schema --max-functions N`。** 不限额时，`schema` context 模式无论 `--inclusion` 取什么都输出*完整*骨架：1035 函数的项目连 `minimal` 都有 ~674 KB（~190k token），`standard` ~830 KB。`minimal` 只是丢弃 contracts/obligations 段——它是细节级别，**不是**尺寸限制。唯一有效的尺寸控制是 `budget` 和 `schema --max-functions`。
   - 从 `budget` 开始（建议 800–1500 token）；只在需要 XML 骨架形态时用限额 `schema`。绝不默认 `full`。
   - 加 `--query` 让排名偏向当前任务（命中函数有加分；输出带可解释的 `reasons`）。
   - **语义地图 → 记忆联动**：拿到 `budget` / `query` 的命中函数名后，用 `mem_search` 以「函数名 + 当前任务意图」查一次跨会话记忆（如 `_site_stats 首页慢查询缓存为什么这么设计`），优先采纳 `decision` / `bugfix` / `gotcha` 类条目（为什么这么设计、踩过什么坑、被否决的方案）。纯函数名会混入过程记录，务必带上任务意图。记忆回答「为什么」，语义地图回答「现在是什么」；记忆里的函数名/行号可能与源码不符，引用前先用 `ailang query` 确认仍存在。不要把语义层输出写回记忆。
   - 只有真正需要某个函数的完整语义时才调 `schema --hydrate <fn>`。
   - `budget` 的 `estimated_tokens` 是硬上限（chars // 4）；`schema --max-functions` 按同一语义排名保留 top-N，`--json` 模式下报告 `total_functions` / `selected_functions`。`schema` 直接输出纯 XML 以省转义开销（要完整响应用 `--json`）。
   - 注意：HTTP `/api/schema` 尚未填充 `<contracts>` / `<obligations>` 段（响应中为空）；hydrate 仍返回骨架 + 副作用。真正的契约逻辑用 `ledger`（第 9 步）或库 API（见「能力边界」）。

3. **结构化查询**（避免盲目 grep 式搜索）：
   ```bash
   python scripts/ailang.py query --field dependencies --op contains --value helper
   python scripts/ailang.py query --field effects --op contains --value network
   ```
   支持 `field = function_name | dependencies | effects`，`op = equals | contains`。

4. **漂移检测**（语义层是否腐烂）：
   ```bash
   python scripts/ailang.py check-drift --snapshot snapshot.json
   ```
   快照文件可以是快照对象的纯数组，或对象 `{"observed_source_hash": "...", "snapshots": [...]}`。确切格式见 `references/api-contract.md`（`POST /api/check-drift`）。

5. **按诊断修复**：读 `references/diagnostic-codes.md`，按每个诊断码执行对应动作。

6. **符号变更分类**：对比两套符号集（数组或 `{id: fingerprint_tokens}`）：
   ```bash
   python scripts/ailang.py symbols --before @before.json --after @after.json
   ```
   返回五类：`renamed / moved / drifted / added / removed`。只有集合里带 fingerprint tokens 才能检出 rename 和 drift；纯 `list[id]` 只能检出 moved / added / removed。

7. **效果规则**：查看外置规则，或按调用名匹配：
   ```bash
   python scripts/ailang.py effect-rules
   python scripts/ailang.py effect-rules --match requests.get
   ```
   规则表在内核仓库（`rules/effects.yaml`），由 `GET /api/effect-rules` 以解析后的 JSON 提供；此命令要求内核在线，插件包不携带本地副本。返回 `{call_name, effects}`；与解析时的效果推断一致。

8. **漂移报告**：生成报告 + 断言 + 时间线 + SARIF（在 `check-drift` 基础上加时间线和 SARIF）：
   ```bash
   python scripts/ailang.py drift-report --snapshots @snapshots.json \
       --observed-source-hash <sha256> --max-drifts 0
   ```
   `--snapshots` 接受快照对象的 JSON **数组**（`@file` 或内联）；对象包装 `{"observed_source_hash": ..., "snapshots": [...]}` 也接受。`--per-file-observed` 接受逐文件当前哈希做精确对账；默认任何漂移都判失败，`--no-fail-on-any-drift` 可关闭。
   返回 `{report, suite, timeline_markdown, sarif}`。

9. **契约信任对账**：检查三态义务与空洞契约，提供 `before` 时检测契约削弱：
   ```bash
   python scripts/ailang.py ledger --contract @contract.json \
       --verifier-environments @envs.json --before @before.json
   ```
   `contract` 形如 `{"function": "f", "obligations": [{"name": "post", "state": "proved"}]}`；
    `state` ∈ `proved|runtime_check|assumed`，`verifier_environments` 中的 `null` 表示跳过。
    默认严格模式；`--no-strict` 关闭。返回 `{ledger, diagnostics}`。

   **两套正交的三态系统——不要混淆：** 账本状态（`checked/skipped/unknown`）完全由 `verifier_environments` 决定（字符串值 → `checked`，`null` → `skipped`，缺失 → `unknown`）；它们**不读**义务声明的 `state`。声明为 `assumed` 但带验证器环境的义务会在账本里显示 `state: checked`，同时 `CONTRACT_UNTRUSTED` 仍单独报告——这是设计如此（声明状态不能当证据）。永远不要把 `assumed + checked` 读成「已验证」。

## 能力边界（本技能不暴露什么）

本 CLI 覆盖 HTTP 内核端点。部分 ailang 能力**只有 Python 库 API**（无 HTTP 端点、无技能命令）——在 Python 进程内 `pip install -e .` 时可用，不通过本技能。需要时直接调库，并告知用户这需要 Python 包：

- `contracts.py` — 函数级契约验证 + 自动修复循环（`ContractVerifier().repair(...)`）。与 `ledger`（用 `trust.py` 三态义务）不同。
- `trust.py` — `TrustChecker` 三态义务信任检查（`ledger` 命令呈现其对账结果；原始检查器仅库内）。
- `constraints.py` — 把语义层输出约束编译成 JSON Schema / 正则并校验（仅语义层，绝不约束宿主代码）。
- `uncertainty.py` — 绑定义务状态的不确定性标记 + 人工审核队列。
- `taskview.py` — 按标签做任务条件化的语义单元切片（实验用它注入 ~400 字符任务相关上下文；尚无 HTTP 入口）。
- `history.py` — 语义演化历史（决策版本与理由）。
- `tokenopt.py` — `CompactSyntax` 紧凑编码（也经 `budget` 输出的 `text` 呈现）和 `Renderer` 人审核美化渲染。
- `crosslang.py` — `SemanticIR.emit()` 多宿主签名 stub 与 `supports()` 平台检查。

任务确实需要其中某项时用 Python API；不要声称本技能暴露了它。

## 反自欺清单（必须遵守）

- 语义层是**草稿**：只含从源码客观可导出的骨架；不要推测行为结论；契约/副作用的语义完备性需要另行验证。
- 字符级匹配不等于正确：诊断码 `CONSISTENCY_DRIFT` 只说明「哪里漂了」，**不说漂移类型**，也无法区分无关的正常演化——需要人判断。
- 契约修复触发 `CONTRACT_WEAKENED`（义务被降级或删除）是反作弊信号——**不要当作已修复**；恢复原义务或补真实验证。
- pytest 全绿 + 解析成功 ≠ 语义层对 AI 真的有用；那是未验证假设，见项目 README 的「Experimental Evidence」。

## 资源

- `scripts/ailang.py`: 内核命令行封装（stdlib urllib，无额外依赖）
- `references/diagnostic-codes.md`: 诊断码、严重级别与对应修复动作
- `references/api-contract.md`: HTTP 端点与请求/响应格式（含 `POST /api/budget` 和 `POST /api/schema`）
