"""众包 A/B 验证工具链（experiments/community/）。

贡献者用自己的模型/项目/判定器跑三组 A/B（A=裸源码、B2=裸符号清单、
B=完整 ailang 语义层），默认只提交脱敏指标包，答案自愿附带。
核心纯逻辑在 :mod:`experiments.community.experiment`。
"""
