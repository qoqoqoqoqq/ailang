# 真实 bug 基准实验报告（realbugs v1，2026-12-19）

## 目的

用户指出手工变体 bug 太浅、无法测出推理价值。本轮从开源项目**历史 CVE/修复 commit** 抓取真实缺陷的修复前代码，只给 bug 版本不给对照，让模型自己发现缺陷——这才测得出语义机制的推理价值。

## 基准构成（5 个真实 bug，按难度分档）

| ID | 项目 | 缺陷 | 难度 | 来源 |
|---|---|---|---|---|
| R1 | psf/requests | rebuild_proxies 把 Proxy-Authorization 写回 headers，https 隧道/重定向时凭据泄露 | hard | [GHSA-j8r2-6x86-q33q / CVE-2023-32681](https://github.com/psf/requests/security/advisories/GHSA-j8r2-6x86-q33q) |
| R2 | urllib3 | Cookie 不在 remove_headers_on_redirect 默认集合，跨域重定向泄露 Cookie | hard | [fix 0122035](https://github.com/urllib3/urllib3/commit/01220354d389cd05474713f8c982d05c9b17aafb) |
| R3 | django | annotate/extra 的列别名未校验直接拼 SQL → SQL 注入 | hard | [CVE-2022-28346 fix 93cae5c](https://github.com/django/django/commit/93cae5cb2f9a4ef1514cf1a41f714fef08005200) |
| R4 | Pillow | GIF 帧 extents 超画布改写 _size 且无 decompression bomb check → 内存放大 | medium | [CVE-2022-45198 PR#6402](https://github.com/python-pillow/Pillow/pull/6402) |
| R5 | cpython asyncio | _process_exited 遍历 pipes 时 pipe 可能尚未连接（竞态）→ 崩溃 | expert | [gh-88050 PR#97951](https://github.com/python/cpython/pull/97951) |

判定：词表判定器（must_have + 每维度一组），复核后修正 R1 两次过严（可接受触发路径有 3 条：https 隧道 / 环境代理与显式代理混合 / 带凭据代理+重定向换主机），规则有单测。

## 结果

| 模型 | A | B2 | B | 备注 |
|---|---|---|---|---|
| doubao-lite | 4/5 | 3/5 | 3/5 | A 败 R1（初判），三组 hard 各败 R2 |
| deepseek-economy | 5/5 | 5/5 | 5/5 | 全对 |

## 发现

1. **天花板被打破**：doubao 上三组都没满分（R2 跨模型一致 miss——只盯 Authorization 没想到 Cookie，正是真实 CVE 的隐蔽点）。真实 bug 基准确实比变体题难。
2. **深挖后无语义机制正收益**：doubao 上 B=3/5 ≤ A=4/5。人工复核 doubao 的 B 组失败：
   - B/R5（expert）把竞态误读成"残留数据丢失"，A/B2 反而答对；
   - B2/R4 把资源放大误读成"内存泄漏"。
   语义层没有帮助模型发现这些需要跨概念联系的缺陷；多出的 ~1100 token 上下文甚至轻微分散注意力（B 组在这两个 miss 上给出的分析更长但更偏）。
3. **deepseek 全对**说明对更强模型 5 题还是不够难；但 doubao 的数据已经说明：**在这些真实缺陷上，语义层既没有帮助弱模型发现 bug，也没有增强强模型**。契约类语义信息（"此函数有白名单约束"）与"找出这段代码哪里有缺陷"的任务形态不匹配——缺陷在于代码**没有**某个校验（缺失型缺陷），而语义层描述的是**存在**的契约。这解释了为什么契约语义层在缺失型缺陷上无增量。
4. 语义层若要在此类任务产生价值，需要编码**应存在而缺失**的约束（"调用方契约：重定向时必须剥离 Cookie/凭据"类负向契约），这超出了当前语义层从源码客观提炼的范围。

## 结论

- 真实 bug 基准（rb-v1）可用：5 题成功打破变体题天花板，R2 对两个模型都是有效区分点。
- 语义机制的推理价值在缺失型安全缺陷上**没有可测收益**；"AI 维护语义层帮助发现 bug"的假设目前无证据支持。
- 后续：扩到 15-20 题（覆盖更多缺失型/竞态型缺陷）并加一轮 B3 组（语义层+显式提示"注意对照契约检查缺失校验"）才能检验"定向提示"形态是否有价值。

## B3 组追加实验（语义层 + 定向提示，2026-12-19）

B3 = 完整语义层 + 定向指令"逐条对照契约/义务，检查缺失的校验或剥离动作；特别检查跨边界传递时缺清理、拼接/存储路径缺白名单"（通用方法论，无具体缺陷内容，有防泄露单测）。

| 模型 | A | B2 | B | B3 |
|---|---|---|---|---|
| doubao-lite | 5/5 | 4/5 | 2/5 | 3/5 |
| deepseek-economy | 5/5 | 4/5 | 5/5 | 5/5 |

复核结论：
1. **B3 修复了 B 的一部分失败**（doubao R1：B 失败、B3 通过），但代价更高（10697 token vs A 3915）。
2. **doubao B3/R2 仍真 miss**：定向提示让模型正确建立了"重定向剥离"框架，但领域知识缺口（想到 Cookie）没被补上。
3. **doubao B3/R5 出现严重负迁移**：模型把 sample_app 语义层的义务（`_scrub` 清洗、parse 白名单、缓存键）**硬套到无关的 asyncio 子进程代码**上，产出系统性错误结论。语义层与目标代码领域不匹配时，契约条目成了误导源——这是比"无收益"更强的负证据。
4. deepseek 上 B3=B=5/5：更强模型不受误导，但定向提示也只多花 2100 token 没带来增量。

**最终结论（三轮实验合并）**：语义机制在缺失型缺陷上的价值假设被否定——既无正收益（v1），定向提示形态也无法产生增量（B3），且领域不匹配时有实证负迁移。当前语义层的合理定位维持不变：自动维护的符号索引（导航效应，B2 的 200 token 已拿到主要收益）。负向契约（"应存在而缺失"）形态若要验证，需要语义层本身升级为可跨项目泛化的约束知识库，而非当前单项目提炼的条目。

## 产物

- 基准：`experiments/realbugs.py`（snippet 修复前代码 + 判定词表）
- runner：`experiments/run_realbugs.py`（支持 A/B2/B/B3 四组）；测试：`tests/test_realbugs.py`（8 个）
- 数据：`experiments/results/20261219T142814Z-rb-lite.json`、`20261219T143008Z-rb-deepseek.json`（判定修正以本报告表格为准）
- B3 轮数据：`20261219T143519Z-rb-b3-lite.json`、`20261219T143701Z-rb-b3-deepseek.json`
- 来源 commit：requests 74ea7cf7、urllib3 0122035、django 93cae5c、Pillow PR#6402、cpython PR#97951
