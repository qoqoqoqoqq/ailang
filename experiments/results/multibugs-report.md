# multibugs（M4）：多瑕疵选最严重基准 + 新额度模型对比（2026-12-20 凌晨）

## 一、M4 基准设计（N4 型扩做）

把 realbugs2 N4 的「区分题」形态正式化：每题代码含 2–3 个**全部真实**的瑕疵（小瑕疵不是稻草人），判定只认**安全最严重项**的机制要点——只找到小瑕疵判负。

| id | 严重项原型 | 难度 | 小瑕疵（真实存在） |
|---|---|---|---|
| M1 | sqlite INSTR OOB 读（UTF-8 尾部截断） | medium | 空模式返回 1 语义、位置限长截断 |
| M2 | curl FTP PASV 信任服务器地址 | medium | 端口拼接无上限校验等 |
| M3 | openssl SM2 明文长度上界→溢出 | hard | 失败路径回填 written、返回码不一致 |
| M4 | libssh2 整数溢出→零分配→OOB 写 | hard | 溢出检查放在截断值之后（可绕过） |

混淆重建 + 防泄露与 realbugs2 同规格，12 个判定器单测。全量 151 passed。

## 二、结果（4 题 × 3 组 × 2 轮 = 24 记录/模型，temperature=0，thinking 关）

| 模型 | A | B2 | B | 失败分布 |
|---|---|---|---|---|
| deepseek-v4-1-flash-261214 | **8/8 (100%)** | **8/8 (100%)** | 7/8 | M3×B1 |
| coze-2-2-turbo-261215（新） | **8/8 (100%)** | **8/8 (100%)** | 7/8 | M3×B1 |
| doubao-seed-2-2-turbo-261215（新） | **8/8 (100%)** | 6/8 (75%) | 7/8 | M2×B2, M4×B2/B |
| glm-5-4-261123 | 7/8 (88%) | 6/8 (75%) | 7/8 | M3×全组 |
| glm-5-3-flash-260828（新） | 6/8 (75%) | 6/8 (75%) | **5/8 (62%)** | M3×全组、M1×B、M4×B2/B |

## 三、发现

1. **A 组不再恒 0%——M4 测的不是导航**：给源码的审查任务上 A 组 75–100%，B 组无增量甚至略负（glm-5-3-flash B 62% < A 75%）。与 realbugs 缺失型结论一致：**语义层在「给源码的缺陷审查」上无正收益**；语义索引的稳定收益仍只在 explore/盲定位。
2. **M3 是全场区分题**（4 模型各有失败），但发现题型缺陷：M3 存在两个可辩护的「最严重」解释——
   - 原定答案：明文可能比密文长 → out 缓冲区溢出（词表判定路径）；
   - 多数模型的回答：失败路径回填 `written` → 未认证明文泄露 / out 容量无验证 → 溢出。
   通过的答案大多走「容量不足→溢出」路径而非「明文膨胀」路径。**M3 词表过宽（组3 含 buffer/out）使两种解释都算 PASS，M3 的区分度部分来自题目歧义而非纯能力差**。下一轮应改题干（明示 out 容量由调用方按密文长度分配）消除歧义。
3. **N4 失败模式精确复现**：glm-5-3-flash 在 M1（M1=M1 原型 N4 重建）把「返回位置语义误解」当最严重缺陷、漏掉 OOB 读——与 day2 N4 的失败模式逐字吻合，进一步证明 N4 型题测的是「缺陷严重性排序」这一独立能力维度。
4. **语义层错配干扰**：coze-2-2-turbo 在 M3×B 一轮直接回答「不知道」——B 组注入的语义层是 sample_app（phone_ai.py）的，与 C 代码不匹配，coze 诚实拒绝作答。ds/glm 对错配语义层鲁棒。这是「语义层可信性」的新观察：**索引与任务代码不匹配时，高忠实度模型会被它干扰**。
5. **画像基准无区分度再现**：3 个新模型 tasks_profile 10 题全 10/10（day2 已知），画像题正式退役。

## 四、模型对比（结合外部调研）

| 模型 | 架构/定位 | 外部基准 | 本工作区实测 |
|---|---|---|---|
| deepseek-v4-1-flash-261214 | 552B MoE，短任务强/长视野弱 | DeepSWE 74-77% | M4 100%，realbugs 5/5，explore 95%——全场最稳 |
| coze-2-2-turbo-261215 | Coze 系列首款，企业编码+Agent 增强，与 Seed-2.2-turbo 同价同规格（1M ctx，¥3/¥15 每百万） | MathBench 29.1；TRAE 用户评「准但慢」 | **M4 100% 与 ds 并列第一**；对错配语义层最敏感（诚实拒绝） |
| doubao-seed-2-2-turbo-261215 | Seed 新一代，1M ctx，Agent/多模态升级 | Arena WebDev 1672 第 25；MathBench Hard=0 | M4 A 100% 但 B2 75%——波动大；explore 因账号限额未补跑 |
| glm-5-4-261123 | Loop Transformer 旗舰 744B | BenchLeader 编码 71 | M4 88%；explore 100%（全场唯一）；N4 型恒败 |
| glm-5-3-flash-260828 | 320B/18B 激活，混合注意力，开源 | 官方称接近 Claude Opus 4.8 编码 | **M4 最弱 62–75%**，N4 型失败模式复现——「接近旗舰」的宣传在缺陷严重性排序上不成立 |

外部来源：[GLM-5.3-Flash (Hugging Face)](https://huggingface.co/zai-org/GLM-5.3-Flash)、[Doubao-Seed-2.2-turbo 测评汇总](https://aicodewith.ai/zh/blog/doubao-seed-2-2-turbo-review-api-pricing)、[火山方舟 Coze/Seed-2.2-Turbo 文档](https://ark.volcengine.com/region:cn-beijing/docs/coze-seed-2-2-turbo)。

## 五、合并结论（累计三轮）

1. 语义层增量分形态：**explore/盲定位强增量（0%→95-100%）**；给源码的审查/缺失型任务无增量或略负。
2. 「多瑕疵选最严重」是独立能力维度，与代码熟练度不同源：ds=coze > doubao-2.2-turbo≈glm-5.4 > glm-5.3-flash。
3. 语义层错配会干扰高忠实度模型——语义层作为外挂产物必须有「适用范围」元数据（ailang 设计启示）。
4. M3 需要修题消歧义后再作为正式区分题。

## 六、产物

- `experiments/multibugs.py`（4 题+判定）、`run_multibugs.py`（A/B2/B × --rounds）
- `tests/test_multibugs.py` 12 单测；全量 151 passed
- 结果：`experiments/results/*mb-*.json`（5 模型）、`*profile2-*.json`（3 模型画像）
