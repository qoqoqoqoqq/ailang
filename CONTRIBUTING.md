# 贡献指南（CONTRIBUTING）

感谢关注 ailang！第一版是实验版，欢迎任何形式的贡献——尤其是**负结果**（见下）。

## 许可协议须知（必读）

- 本项目采用 **MITNC-1.0**（"MIT + No Claude"），**不是 OSI 认证开源协议**（source-available）：排除 Anthropic, PBC 及其关联方的一切使用、训练、微调、蒸馏与评估权利，其余主体享有 MIT 基础上的宽松许可。详见 [LICENSE](LICENSE)。
- **提交 Issue、PR 或任何形式的贡献，即视为同意你的贡献以 MITNC-1.0 授权本项目**（不要求你转移版权）。
- 由于协议非 OSI，本项目暂不参与 OpenSSF Scorecard 等假定 OSI 协议的治理计划。

## 环境准备

要求 Python ≥ 3.11：

```bash
git clone <repo-url> && cd ailang
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e '.[all]'        # 国内网络加 -i https://pypi.tuna.tsinghua.edu.cn/simple
.venv/bin/python -m pytest tests/ -q    # 全部通过后再提交
```

## 提交规范

- commit message 用 [Conventional Commits](https://www.conventionalcommits.org/zh-hans/)（`feat:` / `fix:` / `docs:` / `test:` …），与现有历史一致。
- 新功能请附带测试；改语义层相关模块（`contracts.py` / `trust.py` / `constraints.py` / `consistency.py`）前先读[设计文档](docs/superpowers/specs/2026-12-19-ai-language-design.md)的「外部核实与修订」一节。
- 绝不提交：API key、`.env`、宿主项目源码、实验原始 JSON。脱敏自查通过后再提交。
- **改动代码库后刷新语义层快照（收尾 checklist）**：如果目标仓库维护着 ailang 语义层，代码变更后须重跑 `parse` + `check-drift`（或 `drift-report`），确认快照与源码一致再收尾——这是流程要求，不依赖 AI 会话记忆。

## 最需要的贡献（help wanted）

1. **众包 A/B 验证**：用自己的代码库和模型跑三组对照，提交脱敏结果包（须填 `--model` 模型名，云端/本地请标注）——**可正可负都欢迎**，负结果同样是有效贡献；特别欢迎本地部署模型的结果，以检验「云端能力强时语义层增量被掩盖、本地模型收益是否更大」这一开放问题。指南见 [docs/community-ab.md](docs/community-ab.md)。
2. 同权重端点重判、Python adapter 增强、编辑器插件、token 成本控制（见 README「需要社区帮忙」）。
3. 文档与翻译（如 README 其他语言版本）。

## 行为准则

参与本项目即同意 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)。
