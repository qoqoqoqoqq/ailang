# 众包 A/B 验证：参与指南

> 核心假设「AI 维护的语义层让 agent 更快/更准」**尚未验证**。本工具链邀请你用
> 自己的代码库和模型跑一次对照，帮助判断它是否泛化。**结果可正可负，两者都欢迎**——
> 负结果同样能让我们少走弯路。贡献不要求你相信这个假设，只要求判定口径诚实、固定变量。

## 一、背景与诚实的 framing

我们此前的隔离实验有一个必须说清的发现：**可观测收益主要来自导航效应（裸符号索引），
语义机制暂无增量证据**。也就是说，把函数名列表喂给模型可能已经拿到大部分好处；
「完整语义层（effect / 依赖 / 契约 / 义务）是否额外有用」还没有证据。

因此众包**必须跑三组**，而不是只对比「有语义层 vs 没语义层」：

| 组 | 题面内容 | 目的 |
| --- | --- | --- |
| A | 裸源码片段 | 基线，无索引 |
| B2 | 源码 + 裸符号清单（只有函数名，约 200 token） | 控制导航效应 |
| B | 源码 + 完整 ailang 语义层（`schema.render_context` 生成，不内联实现体） | 检验语义机制增量 |

只有 B 相对 B2 的差值，才回答「语义机制是否有用」；B2 相对 A 的差值，则回答
「导航效应有多大」。请务必三组都跑，缺任一组都无法区分这两种效应。判定仍由你
本地完成，我们只汇总脱敏指标。

## 二、三步参与

### 第 1 步：准备题库 JSON 和贡献者适配器

题库 JSON 顶层是数组，或 `{"tasks": [...]}`。每条任务：

```json
{
  "task_id": "T1",
  "question": "哪个函数会发起网络请求？只回答函数名。",
  "source_snippet": "def fetch_user(uid):\n    return http_get('/users/' + uid)\n",
  "symbols": ["fetch_user"],
  "semantic_xml": "<ailang_context schema_version=\"1\">...</ailang_context>"
}
```

- `task_id` / `question` / `source_snippet` / `symbols` 自填。
- `semantic_xml` 与 `semantic_project_root` **二选一**：
  - 有 `semantic_xml`：CLI 原样使用；
  - 只有 `semantic_project_root`：CLI 调 `ailang.schema.render_context` 从项目生成
    完整语义层（`inclusion="full"`），不截断、不摘要、不内联实现体，避免有损压缩。
    相对路径先按当前目录解析，再按题库文件所在目录解析。
- 若没填 `symbols` 但给了项目根，CLI 用项目函数名兜底；仍建议自填并把裸清单
  控制在约 200 token，以对齐隔离实验口径。

适配器是一个 `.py` 文件，提供两个函数（模板见
[`experiments/community/ab_template.py`](../experiments/community/ab_template.py)，
可直接复制修改）：

```python
def call_model(prompt):
    # 用你自己的模型；key 从环境变量读取，绝不写进文件或打印
    return answer, input_tokens, output_tokens, latency_sec

def judge(task_id, answer):
    # 字符级判定；不同代码库规则不同，由你本地决定
    return True / False
```

### 第 2 步：跑 run 生成 bundle

```bash
cd <ailang 仓库根>
.venv/bin/python -m experiments.community.cli run \
  --tasks path/to/tasks.json \
  --adapter path/to/my_adapter.py \
  --model "模型名（必填，如 qwen3-coder-30b / doubao-seed-2-1-lite）" \
  --out path/to/bundle.json
# 如自愿附带答案，再加 --include-answers
```

`--model` 为**必填且写入每条记录**：`submit` 会拒绝空模型名，`collect` 会列出各 bundle 的模型来源，
这样我们收到别人的实验包时能确认ta用的是哪个模型，并按模型分层对比，不会把云端与本地模型混在一起。
CLI 只做编排：动态加载适配器、生成三组题面、各跑一次、打包写出。
**CLI 不内联任何模型密钥**，密钥只存在于你的环境变量和适配器运行时。

### 第 3 步：提交 bundle / 别人 collect

提交前可先本地校验：

```bash
.venv/bin/python -m experiments.community.cli submit path/to/bundle.json
# 如需重新脱敏打包：submit bundle.json --include-answers --out bundle_with_answers.json
```

汇总多个包（你自己的多模型/多项目，或别人提交的包）：

```bash
.venv/bin/python -m experiments.community.cli collect \
  bundle_a.json bundle_b.json bundle_c.json --out summary.json
```

输出按组显示 A / B2 / B 的解决率、总 token 和相对 A 的 token 差，
并在表前列出各 bundle 的 `model` 字段（仅来自本地 bundle 内容，不联网识别、不推断身份），
并给出 B−A 的解决率差与 token 差。

## 三、隐私边界

- **默认只提交脱敏指标**：每条记录只含白名单字段
  `task_id / group / model / passed / input_tokens / output_tokens / latency_sec`。
- **答案自愿附带**：7 个必交字段之外，只有显式 `--include-answers` 才写入 `answer`，且打包前经路径/密钥脱敏
  （绝对路径→`[path]`，`sk-...`/`AKIA...` 及 `ARK_API_KEY` / `API_KEY` / `SECRET_KEY` / `ACCESS_KEY` / `TOKEN` / `PASSWORD` 的 `KEY=value` 形式→`[redacted]`）。
- **prompt 永不收集**：题面、源码片段、语义 XML、项目路径都不进 bundle。
- **字段白名单即校验红线**：`submit` / `collect` 会拒绝含 `prompt`、`source_snippet`、
  `semantic_xml` 等非白名单字段的包。
- 适配器里的密钥只读环境变量；请不要把 `.env`、真实 key、原始题库一并提交。

## 四、提交方式

1. 首选 **GitHub issue 附件**：新建 issue，贴 `bundle.json` 附件，并简要写明模型名、
   任务数、是否附带答案，以及你的判定口径（一句话即可）。
2. 或提 **PR**：把 bundle 放到 `experiments/results/community/` 下（同 PR 附简短说明）。
3. **若你使用的 fork/副本未配远程**：先本地跑 `collect` 汇总留档，等远程配置好后再补交；
   不要把包含绝对路径或密钥的原始文件提交。

**关于「能否收到别人的实验消息」**：本项目没有服务端收集端点，也不自动联网回传。
贡献通过 GitHub issue 附件 / PR 提交，`collect` 只在本机读取你手里的 bundle 文件；
请到仓库的 [Issues](https://github.com/qoqoqoqoqq/ailang/issues) 查看他人提交的实验包，
下载后用 `collect` 汇总。这样 Contributor 的模型名、token 与判定口径都可追溯，且不会误收隐私数据。

## 五、为什么特别欢迎「本地部署模型」的结果

云端旗舰模型（如 GPT / Claude / Gemini 系列）本身上下文与推理能力很强，即使没有语义层，
也常能从裸源码里自己推断出副作用、依赖与契约——这会让 A / B2 / B 三组都逼近天花板，
语义层的**增量**被模型能力掩盖（floor/ceiling effect）。因此我们在考虑：
**对本地部署的中小尺寸开源模型（如 Qwen / Llama / DeepSeek 蒸馏版等），
ailang 提供的结构化语义层帮助会不会更大？**

这是一个待验证的开放问题，不是预设结论，欢迎用你的本地模型跑同一套三组对照来回答：
- 若本地模型在 B 相对 B2 / A 上提升明显，而云端模型在三组间差距很小，说明语义层的价值主要在于
  **弥补弱模型的上下文推理短板**，那么「本地部署 + 语义层」会是一条更具性价比的路线；
- 若云端与本地提升幅度接近，或 B 相对 B2 没有增量，则说明收益主要来自导航效应（裸符号清单），
  与模型强弱无关，这同样是有价值的结果。

提交时请务必用 `--model` 写清模型名与部署方式（云端 / 本地，如 `--model "qwen3-coder-30b (local)"`），
并如实报告 token 与耗时——本地模型的延迟与 token 口径和云端不同，分开归因才有意义。

## 六、中立说明

这是一次验证，而不是一次宣传。我们不知道结果会指向哪边：如果 B 不比 B2 好，
那说明语义机制在当前任务上没有增量，这同样是有价值的结论；如果 B2 已经接近 B，
我们也想知道。请固定变量（同模型、同任务、同判定），如实记录 passed 与 token，
不要为了让结果「好看」而调整判定门槛。贡献结果可正可负，我们都欢迎。
