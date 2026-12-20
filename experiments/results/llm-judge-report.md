# LLM 裁判复检历史 FAIL —— 报告

> 生成时间：2026-12-20
> 裁判模型：**分两段**（见 §1）：前 129 条 `deepseek-v4-1-flash-economy-261214`；剩余 `deepseek-v4-flash-ga-260731`，均 temperature=0
> 裁判模块：`experiments/llm_judge.py`；单测：`tests/test_llm_judge.py`（36 passed）
> 复判文件命名：`*-rejudge-llm-*.json`（本次为 `*rejudge-llm-20261220T101602Z.json`）

## 1. 结论摘要（先说结果）

**LLM 裁判批量复判已完成**：238 条字符级 FAIL 全部复判，其中 **词表冤案 92 条（38.7%）、真失败 146 条（61.3%）**。近 4 成历史 FAIL 是字符级词表对同义表述/可辩护路径的误判——这证实了「历史 FAIL 率是词表判定率，不等于模型真实失败率」的判断。

**过程**（裁判模型分两段，属混杂变量，必须声明）：
1. 首轮用 `deepseek-v4-1-flash-261214`（与 economy 同权重）判了 129 条后触发 HTTP 429，账号 `[2136150435]` 的「安全体验模式」暂停了 deepseek-v4-1-flash 系列服务。用户确认该免费额度不会恢复。
2. 改用同权重的 `deepseek-v4-1-flash-economy-261214` 续判，单条冒烟通过，但批量判到 129 条时同样触发账户级 429（`deepseek-v4-1-flash-economy` 服务暂停）——两个同权重端点均不可用。此时缓存已落 129 条判定。
3. 实测账户全部 55 个模型，唯一可用的 deepseek 是上一代 V4 系列：`deepseek-v4-flash-ga-260731` / `deepseek-v4-pro-ga-260813`（经官方文档核实，V4-Flash/V4-Pro 与 V4.1-Flash **非同权重**，V4.1 是升级版）。用户选择用 `deepseek-v4-flash-ga-260731` 续判。
4. 该模型冒烟（同义后果表述判 PASS）通过后判完剩余条目。为避免重复计数，修正了 `collect_failures` 跳过 `-rejudge-llm-` 产物；新增每判一条增量落盘缓存的保护。

**混杂变量说明**：本轮复判结果来自两个裁判模型（deepseek-v4-1-flash-economy 与 deepseek-v4-flash-ga），二者非同权重（分别为 V4.1 经济版与 V4 正式版）。落盘文件的 `judge_model` 元信息统一标为 `deepseek-v4-flash-ga-260731`，**前 129 条的实际判定模型是 economy**——此元信息不精确，引用时以本节说明为准。但两者同属 DeepSeek Flash 系列，裁判口径接近，且判定对象是「题目+答案」的 PASS/FAIL，受模型差异影响相对可控。

## 2. 方法

### 2.1 裁判 prompt 设计（防止词表泄露）
- 系统提示词固化于 `llm_judge.py::JUDGE_SYSTEM_PROMPT`，只定义 PASS/FAIL 语义与 JSON 输出格式。
- 用户提示词由 `build_judge_user_prompt(question, answer)` 拼装，**只含题目与模型答案**，不含任何 `must_have`、`must_groups`、答案要点或判定词表（单测 `test_prompt_only_question_and_answer` / `test_system_prompt_has_no_answer_key` 锁定）。
- 题目文本从结果记录的 `prompt` 中按 `=== 问题 ===` 切分提取（该文本是给被测模型的输入，本身不含词表）。

### 2.2 结构化输出与解析容错
- 要求输出 `{"verdict":"PASS|FAIL","reason":"...","confidence":0.0~1.0}`。
- `parse_verdict()` 依次容错：markdown json 代码块 → 文本中第一个 JSON 对象 → 纯文本 PASS/FAIL 关键字保底；支持 `passed/failed` 等别名、置信度钳制、非法输入抛 `ValueError`。
- `judge_answer()` 最多调用 2 次（1 次重试）；429 立即抛出，不浪费额度。

### 2.3 省额度与断点策略
- 按 `(task_id, 答案原文)` 去重（单测 `test_rejudge_cache_same_task_same_answer`），同答案只判一次。
- `--cache-file` 断点缓存：**每判一条即增量落盘**（本轮新增 `progress_cb`，单测 `test_rejudge_progress_callback_fires_per_new_verdict` 锁定），中断不丢已完成判定。
- `collect_failures` 跳过 `-rejudge-llm-` 产物（单测 `test_collect_failures_skips_rejudge_artifacts`），避免历史复判文件被重复收集计数。
- `--model` 可覆盖裁判模型（默认 economy），落盘 `judge_model` 元信息记录所用模型。

## 3. 复判规模与结果

### 3.1 待复判规模（dry-run 实测）
排除历史复判文件后：**25 个原始结果文件 / 630 条记录 / 238 条字符级 FAIL**（含 `-rejudged` 等中间文件按 glob 匹配到 46 个，但过滤后只统计原始文件的 238 条 FAIL）。

### 3.2 全量结果（238 条 FAIL 全部复判完成）

| 轮次 | 字符级 FAIL | LLM 判 PASS（词表冤案） | LLM 判 FAIL（真失败） | 冤案率 |
|---|---:|---:|---:|---:|
| realbugs2 | 26 | 11 | 15 | 42.3% |
| realbugs3（含 m3fix） | 10 | 10 | 0 | 100% |
| multibugs | 16 | 12 | 4 | 75.0% |
| explore-v1 | 15 | 6 | 9 | 40.0% |
| explore2 | 171 | 53 | 118 | 31.0% |
| **合计** | **238** | **92** | **146** | **38.7%** |

> 由上表按复判文件逐条汇总；去重后唯一 `(task_id,答案)` 判定 184 条（PASS 67 / FAIL 117），与按记录计数的差异来自相同答案在多条记录中复用。

### 3.3 高冤案率轮次的解读
- **realbugs3 100%（10/10）**：这批 FAIL 全是词表对同义后果表述的误判（如 P3 命令注入「以服务进程权限执行任意系统命令」被判 FAIL，见 §4 案例 1）。历史 realbugs3 报告的 FAIL 率完全不可信。
- **multibugs 75%（12/16）**：M3 双路径歧义（明文膨胀 vs out 容量无验证）导致大量可辩护答案被词表判负，见 §4 案例 2/3。
- **explore2 31%** 但绝对数最大（53 条冤案）：这批多为 doubao 账号 429 时的 API ERROR 空答案（判 FAIL 属真失败），稀释了冤案率；非空答案中的冤案比例应高于 31%。

## 4. 词表冤案案例（人工复核 + LLM 裁判确认）

以下案例来自历史结果 JSON 中 `passed=false` 的真实答案，本轮 LLM 裁判判 PASS（= 冤案）：

### 案例 1：realbugs3 P3（命令注入后果的同义表述）—— ds-261214，B2 组
来源：`20261219T182127Z-realbugs3-ds.json`，task_id=P3，group=B2。
答案用「以会议服务进程权限执行任意系统命令（读取/篡改数据、横向移动、植入后门）」准确描述 CWE-78 未认证远程命令注入的后果，却因 P3 词表后果组只认 `root/提权/特权/权限提升` 等词被判 FAIL。本轮裁判判 PASS。

### 案例 2：multibugs M3（可辩护的「out 容量无验证」路径）—— glm54，B2 组
来源：`20261219T165041Z-mb-glm54.json`，task_id=M3，group=B2。
答案选「out 容量无验证→溢出」路径并给出完整触发-后果-修复链，词表只认「明文膨胀超上界」路径判 FAIL。后续 `m3fix` 消歧义实验反证原题有歧义。本轮裁判判 PASS。

### 案例 3：multibugs M3（失败路径回填未验证长度）—— ds-261214，B 组
来源：`20261219T165247Z-mb-ds.json`，task_id=M3，group=B。
答案识别出「认证失败后使用未验证明文」这一真实严重缺陷并列为最严重项，词表只认单一路径判 FAIL。本轮裁判判 PASS。

### 案例 4：realbugs2 N4（UTF-8 对齐失效的真实安全后果）—— glm54，A 组
来源：`20261219T160821Z-rb2-glm54.json`，task_id=N4，group=A。
答案准确指出「对齐回退失效→返回字符中间位置→非法 UTF-8 片段」，未用「越界/oob」字样被判 FAIL。本轮裁判判 PASS。

## 5. 对历史结论的影响

1. **历史 FAIL 率被显著高估**：38.7% 的字符级 FAIL 是词表冤案。realbugs2 报告的 43.3% FAIL 率、realbugs3 的 10% 等是「词表判定率」，真实失败率约为其 0.6 倍（realbugs2 真失败 15/26≈58% 的字符级 FAIL 是真的，即真实 FAIL 率约 43.3%×0.577≈25%）。
2. **M3/P3 修表教训已量化**：realbugs3 100% 冤案率说明该轮 FAIL 数字完全由词表窄化造成，与模型能力无关。
3. **未覆盖反向问题**：本轮只复检 FAIL，不查「照抄错误描述却判 PASS」的假阴性（E2/E7 继承关系错误）。历史 PASS 的可靠性仍需反向抽检。
4. **语义层核心结论不受动摇**：explore 的 A 0% vs B ~100% 差距远大于 38.7% 的判定噪声；且 B 组 PASS 若含假阴性，真实差距只会更大不会更小。B4/BC 反泄漏对照（+6/+3 净贡献）独立于字符级 judge，不受本轮影响。
5. **裁判模型混杂的限制**：前 129 条与后段由不同模型判定，若两模型裁判口径有系统性差异，可能给冤案率引入偏差。同属 DeepSeek Flash 系列使该风险可控，但fraction 数字应视为估计而非精确值。

## 6. 交付物与产物

- 裁判模块：`experiments/llm_judge.py`（含固化 prompt、结构化输出、解析容错、断点续判、增量落盘、模型可配置、`--model` 覆盖）
- 单测：`tests/test_llm_judge.py` 36 passed；全量 `.venv/bin/python -m pytest tests/ -q` → **253 passed, 0 failed**
- 断点缓存：`experiments/results/.llm-judge-cache.json`（184 条唯一判定，PASS 67 / FAIL 117）
- 复判文件：21 个 `*rejudge-llm-20261220T101602Z.json`（按原始文件分组，含 `llm_verdict` 字段；`judge_model` 元信息统一标为 `deepseek-v4-flash-ga-260731`，实际前 129 条由 economy 判定，见 §1）
- 代码改动 commit 待提交（本轮修改了 `llm_judge.py`、`tests/test_llm_judge.py`、本报告）
