# 交接规划：ailang 技能双轨化 —— 平台适配版为主，开源版改为「自带英文+声明式适配」

> **历史文档（已被 2026-12-22「技能中文适配终局」取代）**：本文件记录的"双轨方案"已废弃（用户已放弃双轨，改为单一中文平台适配版）。其中「现状基线」仅为当时快照，勿当作当前状态；仓库 `qoqoqoqoqq/ailang` 已创建但代码尚未 push，下述"P2 发布已完成"表述不准确。
> 交接时间：2026-12-22 · 前序会话已完成 v1→v5b description 迭代与首轮中文化适配
> 读者：接手 AI。请先读本文件全文，再读 `.dsh/memory.md` 相关条目（用 wsmem search 检索「双版本」「触发率」「适配版」）。

## 一、用户最终要求（本次会话明确拍板）

1. **仓库技能（开源版）也要适配用户的语言（中文）和本平台（DSH）**——即"中文为主"不再是运行时副本的私有差异，而是**所有自有技能的统一形态**。
2. **开源发布版改为：英文为兼容基底 + 文档明文声明"其他平台/语言的 AI 用户需自行适配定制"**——不再追求 description 双语触发的"开箱即用"，把本地化责任交给下游 AI/用户，开源文档直接写明这一点。
3. 开源仓库的历史记录（git history、既有 commits）**不重写、不篡改**；所有变更以新 commit 前进。

## 二、现状基线（接手前必须核对）

| 路径 | 角色 | 当前状态 |
|---|---|---|
| `skills/ailang/SKILL.md`（仓库根相对路径） | 开源发布源（英文正文，1009 字符双语 description，v0.4.0） | commit `e466343` 后未再动 |
| `skills/ailang/evals/history.json` | v1→v5b 盲测曲线（29/29 = v5b） | 与开源版同步 |
| `~\.dsh\plugins\dsh-ailang-skill\skills\ailang\SKILL.md`（DSH 运行时，非 git 跟踪） | DSH 运行时适配版（正文已中文化，locale 标记 `zh-CN-platform-adapted`） | 上一轮已完成 |
| 同目录 `PLATFORM-ADAPTATION.md` | 适配差异清单 + 同步规则 | 上一轮已完成 |
| `~\.dsh\plugins` 与 `OneDrive\文档\deepseek-harness\default-workspace\plugins` | **同一位置**（无独立副本），运行时只有一份 | 已核实 |
| `experiments/prompt-enhance/ailang-description-versions-*.json` | 盲测数据 v2/v3/v4/v5/v5b | 齐全 |

关键事实：description 1009 字符（规范上限 1024）；29-prompt 去标识盲测是 description 变更的**强制门槛**（正例 ≥29/29 且 E4「已批准 plan 继续执行」不误触发）；v5 曾因删触发短语回退 D1（「继续推进开发」）被拒。

## 三、目标架构（改造后）

```
开源仓库（多平台发布）
├── skills/ailang/
│   ├── SKILL.md              ← 保持现状：英文正文 + 双语触发词 description（兼容基底）
│   ├── PLATFORM-ADAPTATION.md ← 【新增·升格】从"运行时私有说明"变为开源文档的一部分：
│   │                            声明本技能以英文为基底，其他平台/语言用户与 AI 应自行
│   │                            适配正文语言与触发词，附适配方法（见第四节模板）
│   └── ...（references/scripts/evals 不动）
└── README 相关章节 ← 【新增】「Localization / 平台适配」一节，链接 PLATFORM-ADAPTATION.md

DSH 本平台（运行时，不经 git 发布）
└── dsh-ailang-skill 插件
    └── skills/ailang/
        ├── SKILL.md           ← 中文正文版（已完成），description 视第五节决策同步
        └── PLATFORM-ADAPTATION.md ← 改写：从"开源↔运行时差异说明"变为
                                     "本平台特化说明 + 与开源基底的上游同步规则"
```

**注意**：该交接记录写于开源仓库发布之前；GitHub 空仓 `https://github.com/qoqoqoqoqq/ailang` 已创建且 owner 占位已替换，但代码尚未 push（P2 发布未完成），所以当时的"开源文档"仅指仓库内 README/PLATFORM-ADAPTATION.md，落地成本低。

## 四、PLATFORM-ADAPTATION.md（开源版）应包含的内容模板

接手 AI 按此模板撰写（中文撰写，仓库已有中文 README.zh-CN.md 先例）：

1. **声明**：本技能以英文为兼容基底发布；description 内置中英双语触发词覆盖最常见的两种用户语言，其他语言（日语/韩语/欧洲语言等）**不在默认覆盖范围**。
2. **适配责任**：使用其他语言的 AI/用户应自行定制：(a) SKILL.md 正文翻译成目标语言（命令/代码/API 路径/诊断码必须保留英文原样）；(b) description 触发短语补充目标语言的用户原话（保留英文短语不动）。
3. **适配方法**：引用本项目已验证的流程——盲测驱动（29-prompt 去标识 A/B，见 `evals/history.json` 与 `experiments/prompt-enhance/`），改动 description 必须重跑并保持正例 100%、反例 0 误触发。
4. **本地化示例**：指向本项目自身的中文化适配（DSH 运行时副本）作为完整范例：正文中文化、locale 标记、PLATFORM-ADAPTATION 差异清单三件套。
5. **禁止事项**：不要翻译 frontmatter 规范字段；不要翻译 scripts/ 与 references/ 的 API 契约（与内核一一对应）；不要在未盲测的情况下删任何触发短语（记录 v5 回退 D1 的教训）。

## 五、遗留决策点（需要用户拍板或接手 AI 提请确认）

上一轮分析发现的「中文触发空洞」，有两个候选处理路径：

- **决策点 A：英文触发短语的去留**
  现状：适配版 description 与开源版逐字相同（含 3 条纯英文短语 `'audit/review a codebase/PR'`、`'which functions have network effects'`、`'large project, context too big — ...'`，约 150 字符在纯中文 prompt 下命中率趋近零）。
  - 路径 1（推荐）：**开源版保留英文短语**（英文用户仍会这样说话），**适配版换成中文对应短语**（`'上下文放不下/token 爆了，按预算裁剪函数地图'`、`'讲讲这个函数'`），两版 description 有意分叉，分叉记录进两份 PLATFORM-ADAPTATION.md。适配版换词也须跑盲测（新增中文正例）。
  - 路径 2：暂不动，把空洞分析记入 history.json 备注等真实 miss 证据。
- **决策点 B：正文翻译覆盖范围**
  `references/api-contract.md` 与 `diagnostic-codes.md` 目前英文。按第四节"禁止事项"它们不翻译；但 diagnostic-codes 的「修复动作」列是给执行指令用的，可考虑适配版单独中文化（开源版不动）。默认不做，除非用户提出。

## 六、执行顺序（接手 AI 照此推进）

1. 读 `.dsh/memory.md`「双版本策略」条目 + 本文件第二节基线，核对哈希/commit。
2. 向用户确认第五节决策点 A/B。
3. 撰写开源版 `PLATFORM-ADAPTATION.md`（第四节模板）+ README 加「Localization」节——**新 commit，不重写历史**。
4. 同步改写运行时副本的 `PLATFORM-ADAPTATION.md`（改为"上游同步规则"视角，引用开源版）。
5. 若决策点 A 选路径 1：适配版 description 换中文短语 → 盲测（新中文正例加入 eval 集）→ 达标落地 → 更新 history.json。
6. 收尾：wsmem 更新「双版本策略」条目；在仓库根走 git commit；运行时副本不需要 commit（非 git）。

## 七、红线（接手 AI 不可违反）

- 开源仓库 git 历史不重写；CHANGELOG 之外的既有 commit 信息不改。
- description 任何变更必须盲测；禁止在未盲测时删除触发短语（v5 教训：删词导致 D1 回退）。
- scripts/、references/ 的 API 契约内容不翻译、不改语义。
- 运行时副本（OneDrive/`~\.dsh` 同一位置）改动永不回写开源仓库；开源版有错先修开源版再同步。
- 盲测必须去标识（comparator 不知道版本标签），正例/反例/边界例三类的判定准则不放松。
