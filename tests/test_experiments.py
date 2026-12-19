"""实验评测脚手架：指标计算与 A/B 对比。TDD 测试。

方法学要求（设计文档「给后续 AI 的提醒」）：
- 解决率要按任务判定，不是人工感觉；
- 定位准确率用集合 IoU；
- token 成本要扣掉语义层本身占的 token（净收益）。
"""

from experiments.metrics import (
    ExperimentRecord,
    MetricsSummary,
    aggregate,
    compare_groups,
    set_iou,
)


def test_set_iou_basic():
    assert set_iou({"a", "b"}, {"a", "b"}) == 1.0
    assert set_iou({"a"}, {"b"}) == 0.0
    assert set_iou({"a", "b"}, {"a", "b", "c"}) == 2 / 3
    assert set_iou(set(), set()) == 1.0  # 都空视为完全一致


def test_solve_rate_counts_only_passed_tasks():
    records = [
        ExperimentRecord("T1", "A", passed=True, located={"a"}, input_tokens=100, output_tokens=10),
        ExperimentRecord("T2", "A", passed=False, located=set(), input_tokens=100, output_tokens=10),
        ExperimentRecord("T3", "A", passed=True, located={"b"}, input_tokens=100, output_tokens=10),
    ]
    summary = aggregate(records)

    assert isinstance(summary, MetricsSummary)
    assert summary.solve_rate == 2 / 3
    assert summary.task_count == 3


def test_compare_groups_reports_solve_rate_delta_and_net_tokens():
    """B 组（有语义层）解决率更高，但 token 更多——净成本要计入语义层 token。"""
    records = [
        # A 组：无语义层
        ExperimentRecord("T1", "A", passed=True, located={"a"}, input_tokens=100, output_tokens=10),
        ExperimentRecord("T2", "A", passed=False, located=set(), input_tokens=100, output_tokens=10),
        # B 组：有语义层（输入多 50 token 语义层）
        ExperimentRecord("T1", "B", passed=True, located={"a", "b"}, input_tokens=150, output_tokens=10),
        ExperimentRecord("T2", "B", passed=True, located={"b"}, input_tokens=150, output_tokens=10),
    ]

    result = compare_groups(records)

    assert result["A"]["solve_rate"] == 0.5
    assert result["B"]["solve_rate"] == 1.0
    assert result["solve_rate_delta"] == 0.5
    assert result["A"]["total_tokens"] == 220
    assert result["B"]["total_tokens"] == 320  # 含语义层 token
    assert result["token_delta"] == 100


def test_aggregate_computes_mean_location_iou_when_expected_given():
    records = [
        ExperimentRecord("T1", "A", passed=True, located={"a"}, input_tokens=10, output_tokens=1,
                         expected={"a", "b"}),
        ExperimentRecord("T2", "A", passed=True, located={"c"}, input_tokens=10, output_tokens=1,
                         expected={"c"}),
    ]
    summary = aggregate(records)

    # T1 IoU=1/2, T2 IoU=1 → 均值 0.75
    assert abs(summary.mean_location_iou - 0.75) < 1e-9


def test_records_are_grouped_by_model_for_hypothesis_test():
    """换模型后要重测——记录必须带 model 字段，对比可按模型分组。"""
    records = [
        ExperimentRecord("T1", "A", True, {"a"}, 100, 10, model="m1"),
        ExperimentRecord("T1", "A", True, {"a"}, 100, 10, model="m2"),
        ExperimentRecord("T1", "B", True, {"a"}, 150, 10, model="m1"),
        ExperimentRecord("T1", "B", False, set(), 150, 10, model="m2"),
    ]
    m1 = compare_groups([r for r in records if r.model == "m1"])
    m2 = compare_groups([r for r in records if r.model == "m2"])

    assert m1["solve_rate_delta"] == 0.0
    assert m2["solve_rate_delta"] == -1.0  # 模型变强后语义层反而拖累
