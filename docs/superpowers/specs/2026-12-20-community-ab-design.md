# 众包 A/B 验证：让外部贡献者帮我们验证核心假设（短设计）

> 对齐结果（2026-12-20）：形态=贡献包工具链 + 指南；对照=三组；隐私=默认只提交脱敏指标、自愿附答案。

## 意图与为什么

核心假设「AI 维护的语义层让 agent 更快/更准」目前只有小样本、自建项目的证据，且隔离实验发现「可观测收益主要来自导航效应（裸符号索引），语义机制暂无增量证据」。要验证它是否泛化到真实长期代码库，必须让外部贡献者用**自己的代码库和模型**跑对照。当前仓库只有 README 里的文字呼吁，没有可执行的工具——门槛高、格式乱、结果无法汇总。

## 目标 / 非目标

- 目标：别人 clone 后能用自己的模型/项目跑三组 A/B、自动脱敏打包、把包汇总成对比表；判定口径与现有 `experiments/runtime.py`/`metrics.py` 一致。
- 非目标：在线服务、收集源码/路径/密钥、替贡献者做判定（判定仍由贡献者本地完成，包里只带指标 + 自愿答案）。
- 反目标：产出又一份「有语义层更好」的重复结论——必须靠三组区分导航效应与语义机制效应，否则项目没进步。

## 约束

- 只用 stdlib + 现有 ailang 类型；不引入新依赖（贡献者环境可能没有 openai）。
- 隐私：必交字段白名单（task_id/group/model/passed/input_tokens/output_tokens/latency_sec）；答案原文、题面、源码**默认不收**，只有贡献者显式 `--include-answers` 才附带，且打包前做路径/密钥脱敏。
- 判定口径复用 `experiments/metrics.py::compare_groups`（三组 A/B2/B 已支持任意组名）与 `runtime.py` 的字符级 `judge` 思路；众包任务用贡献者自己的判定器（CLI 接受一个 callable 或判定结果文件），不强加内置题库。
- 三组定义：A=裸源码片段；B2=源码+裸符号清单（只有函数名，约 200 token 基线）；B=源码+完整 ailang 语义层（用 `schema.render_context` 生成，不内联实现体）。

## 方案

新增 `experiments/community/` 包，三个入口：

1. `experiment.py`（核心，纯逻辑）：`build_contexts(source_snippet, symbols, semantic_xml)` 生成三组题面；`run_ab(task_id, call_model, groups, judge)` 对每组各跑一次，返回 `CommunityRecord` 列表；`redact(text)` 去路径/密钥；`make_bundle(records, *, include_answers=False)` 产出脱敏 JSON 包；`summarize(bundles)` 复用 `compare_groups` 汇总多个包。
2. `cli.py`：`python -m experiments.community.cli run --tasks <file> --adapter <file> --model <name> --out <bundle.json> [--include-answers]` —— `--model` 必填并写入每条记录，便于确认贡献者所用模型；`submit` 拒绝空模型名，`collect` 列出模型来源。贡献者提供自己的模型调用脚本/适配器与题库；`submit`/`collect` 子命令打包与汇总。CLI 只做编排，不内联任何模型密钥。
3. `docs/community-ab.md`（参与指南）：如何准备题库、如何定义判定、三组怎么跑、隐私边界、提交方式（先 GitHub issue/PR 附件，仓库无远程时可先本地收集）。

`experiments/community/ab_template.py`：给贡献者的最小可改模板（题库 JSON schema + 判定示例 + 模型适配器接口），降低门槛。

## 哪些是我的判断（用户未明说，我补的推理）

- 让贡献者**自带判定**而非内置：不同代码库无法共用 `runtime.py` 里 T1–T15 的字符规则；内置只会逼贡献者改造自己的题来迁就我们的判定。
- B2 用「只有函数名」的裸清单：与隔离实验口径一致，才能与已有结论对照。
- 默认不收答案原文：判定质量无法自动复核是代价，但隐私优先；自愿附答案留给后续人工抽检。

## 验证

- 单测（TDD）：三组题面内容差异、脱敏去除路径/密钥、bundle 默认不含答案、`--include-answers` 才含、多包汇总与 `compare_groups` 一致、判定口径与现有 judge 一致。
- 端到端：用一个假模型适配器（确定性返回）跑通 run→submit→collect，确认汇总表按组显示解决率与 token 差。

## 存储位置

`docs/superpowers/specs/2026-12-20-community-ab-design.md`（本文件）。实现落在 `experiments/community/` + `docs/community-ab.md`。
