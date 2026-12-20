# 多语言支持设计（2026-12-20）

## 意图与为什么

ailang 的现有语义层解析只有 Python（`adapter.py` 用标准库 `ast`），其他语言在 `crosslang.py` 里只是枚举 + 函数签名桩，没有真实解析。用户要求补齐 TS/Rust/Go 的真实支持，并指出项目可辅助本地部署的弱模型编码——后者本轮只补文档。后续用户追加要求支持 C 作为宿主语言（并讨论了"C 作为公共底座不成立、SemanticIR 才是底座"——见本文件「设计决策」节）。

## 目标 / 非目标

- 目标：TS/Rust/Go/C 真实解析出函数/依赖/effect 骨架，并入统一 `ProjectDraft`/`SemanticIR`；server 按扩展名分派解析。
- 非目标：本轮不做契约补全（LLM 补契约留接口，不实现）；不改产品定位代码；不做编辑器插件/Web UI。
- 反目标：解析结果臆测语义行为——只输出源码可客观推导的骨架，遵守设计文档的「不臆测」约束。

## 约束

- 只读宿主源码，不写回；解析失败记录到 `parse_errors` 并继续。
- 保持现有 Python 行为与测试全绿；新字段向后兼容。
- tree-sitter 作为可选依赖，缺失时不影响 Python 解析；本机 pip 用清华镜像。

## 设计决策：C 是宿主语言，不是公共底座

用户曾提出"C 最基础、各语言对 C 支持好，是否该以 C 构造项目更好"。结论：**C 值得作为第 5 种被支持的宿主语言，但不作为中间表示底座**。理由：① 语义层抽取的是高层语义（契约/effect/依赖），转成 C 后 async/ownership/decorator 等语义全部丢失；② 各语言对 C 的"支持好"指 FFI 运行时互操作，不等于语义可互通；③ 项目定位是"外挂层接入宿主语言、不另起炉灶"，强行归一到 C 与此冲突。真正的公共底座是已有的 `SemanticIR`（IRFunction: name/params/effects/origin）——各语言 adapter 映射到它，而非映射到 C。 @2026-12-20

C 的实现细节：`HostLanguage.C` 加入枚举；`multilang.py` 用 `tree-sitter-c` grammar（`.c`/`.h`），函数节点 `function_definition` → `function_declarator` → `declarator`，参数支持 pointer_declarator 嵌套，`///` 与 `/* */` 注释提取 docstring；`emit` 发射 `void name(params) {}` 桩。 @2026-12-20

## 方案

- 解析骨架：用 tree-sitter 多语言 grammar（TS/Rust/Go）统一抽取函数声明、调用依赖、effect 线索，与 Python adapter 同构输出 `FunctionDraft`。
- 补契约接口：定义 `ContractEnricher` 协议（输入 FunctionDraft、输出契约文本/诊断），只留接口不实现，留给后续 LLM 接入。
- server：`/api/parse` 增加 `language` 字段（默认 auto 按扩展名分派）；`/api/parse-all` 批量解析混合项目。
- 文档：README + 设计文档补「辅助本地弱模型」应用场景说明，附历史实验依据（A 组弱模型 0% → B/BC 组 ~100%）。

## 我补的判断（用户未明说）

- 语言范围按现有枚举（TS/Rust/Go），不扩到 Java/C++。
- 依赖用 tree-sitter 而非 LLM 直接解析：客观骨架稳定、可测试、不消耗 token；LLM 补契约作为独立可插拔层。
- 本地弱模型场景的证据来自历史 A/B 数据，但未经专门验证，文档中标注为「初步推断、待专项验证」。

## 验证标准

- 新增 TS/Rust/Go 解析单测覆盖函数/依赖/effect；`pytest` 全绿。
- server 端到端冒烟：混合项目解析命中正确语言。
- 文档更新可核对。
