"""compare_periods 测试：演示问题 D3、D4 与参考结果核对，方向筛选、自动前段。"""

import pandas as pd

from member_agent.data import SNAPSHOT, load_data
from member_agent.tools import compare_periods

D = pd.Timedelta(days=1)


def _manual_metric_change(orders, b_start, b_end, a_start, a_end):
    """手工计算逐会员消费金额变化，返回 (前值, 后值) 表。"""
    before = orders[(orders["订单日期"] >= b_start) & (orders["订单日期"] <= b_end)]
    after = orders[(orders["订单日期"] >= a_start) & (orders["订单日期"] <= a_end)]
    b = before.groupby("会员编号")["品类金额(元)"].sum()
    a = after.groupby("会员编号")["品类金额(元)"].sum()
    return pd.concat([b.rename("前值"), a.rename("后值")], axis=1).fillna(0)


def test_演示问题D3_近90天消费下滑超过30():
    """D3：近 90 天消费下滑超过 30% 的会员 59 人，前段为距今天数 90~180 天。"""
    orders = load_data()["orders"]
    result = compare_periods(
        mode="metric",
        metric="消费金额",
        period_after={"last_days": 90},
        direction="down",
        threshold=0.3,
    )
    # 参考结果 59 人
    assert result["meta"]["row_count"] == 59
    # 与手工计算核对（前段 [snap-180, snap-90]，后段 [snap-90, snap]）
    manual = _manual_metric_change(orders, SNAPSHOT - 180 * D, SNAPSHOT - 90 * D, SNAPSHOT - 90 * D, SNAPSHOT)
    manual = manual[manual["前值"] > 0]
    down = manual[(manual["后值"] - manual["前值"]) / manual["前值"] < -0.3]
    assert len(down) == 59
    # 展示行受 limit 截断，返回的是下滑幅度最大的前 30 人，且都在下滑名单内
    assert set(row["会员编号"] for row in result["rows"]) <= set(down.index)
    # 生效条件包含两段时段
    fields = [f["field"] for f in result["meta"]["filters_applied"]]
    assert "订单日期(前时段)" in fields and "订单日期(后时段)" in fields


def test_自动前段为等长时段():
    """period_before 不填时自动取之前等长时段；start/end 型紧邻且不重叠。"""
    result = compare_periods(
        mode="metric",
        metric="消费金额",
        period_after={"start": "2026-07-01", "end": "2026-07-31"},
    )
    # 后段 31 天，前段自动为 2026-05-31 至 2026-06-30
    filters = {f["field"]: f["value"] for f in result["meta"]["filters_applied"]}
    assert filters["订单日期(后时段)"] == ["2026-07-01", "2026-07-31"]
    assert filters["订单日期(前时段)"] == ["2026-05-31", "2026-06-30"]


def test_方向与持平带():
    """默认阈值 0.1：down 为下滑超过 10%，持平带 ±10% 内不计入。"""
    orders = load_data()["orders"]
    result = compare_periods(mode="metric", metric="消费金额", period_after={"last_days": 90}, direction="down")
    manual = _manual_metric_change(orders, SNAPSHOT - 180 * D, SNAPSHOT - 90 * D, SNAPSHOT - 90 * D, SNAPSHOT)
    manual = manual[manual["前值"] > 0]
    down = manual[(manual["后值"] - manual["前值"]) / manual["前值"] < -0.1]
    assert result["meta"]["row_count"] == len(down)
    # 行内变化判断与变化率一致
    for row in result["rows"]:
        if row["变化率(%)"] is not None:
            assert (row["变化率(%)"] < -10) == (row["变化判断"] == "下降")


def test_整体汇总数字():
    """summary 中包含参与对比数和上升、持平、下降数量。"""
    orders = load_data()["orders"]
    result = compare_periods(mode="metric", metric="消费金额", period_after={"last_days": 90})
    manual = _manual_metric_change(orders, SNAPSHOT - 180 * D, SNAPSHOT - 90 * D, SNAPSHOT - 90 * D, SNAPSHOT)
    manual = manual[(manual["前值"] > 0) | (manual["后值"] > 0)]
    rates = (manual["后值"] - manual["前值"]) / manual["前值"].where(manual["前值"] > 0)
    n_up = int((rates > 0.1).sum() + ((manual["前值"] <= 0) & (manual["后值"] > 0)).sum())
    n_flat = int((rates.abs() <= 0.1).sum())
    n_down = int((rates < -0.1).sum())
    assert f"参与对比 {len(manual)}" in result["summary"]
    assert f"上升 {n_up}" in result["summary"]
    assert f"持平 {n_flat}" in result["summary"]
    assert f"下降 {n_down}" in result["summary"]


def test_演示问题D4_偏好品类迁移():
    """D4：下半年和上半年偏好品类变化的会员 29 人，两段都有消费 154 人。"""
    result = compare_periods(
        mode="category",
        period_after={"start": "2026-07-01", "end": "2026-11-26"},
        period_before={"start": "2026-01-01", "end": "2026-06-30"},
    )
    assert result["meta"]["row_count"] == 29
    assert "两段都有消费 154 人" in result["summary"]
    assert "偏好变化 29 人" in result["summary"]

    # 与手工 pandas 逐个核对
    orders = load_data()["orders"]
    h1 = orders[(orders["订单日期"] >= "2026-01-01") & (orders["订单日期"] <= "2026-06-30")]
    h2 = orders[(orders["订单日期"] >= "2026-07-01") & (orders["订单日期"] <= "2026-11-26")]

    def top_cat(df):
        sums = df.groupby(["会员编号", "品类"])["品类金额(元)"].sum().reset_index()
        return sums.loc[sums.groupby("会员编号")["品类金额(元)"].idxmax()].set_index("会员编号")["品类"]

    joined = pd.concat([top_cat(h1), top_cat(h2)], axis=1).dropna()
    changed = joined[joined.iloc[:, 0] != joined.iloc[:, 1]]
    assert set(row["会员编号"] for row in result["rows"]) == set(changed.index)
    # 返回行都标记为变化
    assert all(row["是否变化"] == "是" for row in result["rows"])


def test_分组对比_按门店():
    """entity 为门店时逐门店对比消费金额。"""
    result = compare_periods(
        mode="metric",
        metric="消费金额",
        period_after={"last_days": 30},
        entity="门店",
    )
    assert "门店" in result["columns"]
    assert result["meta"]["row_count"] >= 1
    for row in result["rows"]:
        assert row["前值"] >= 0 and row["后值"] >= 0


def test_参数校验():
    """mode、时段格式、entity 错误时给出明确提示。"""
    try:
        compare_periods(mode="unknown", period_after={"last_days": 30})
        raise AssertionError("应当抛出 ValueError")
    except ValueError as e:
        assert "mode" in str(e)
    try:
        compare_periods(mode="metric", metric="消费金额", period_after={"days": 30})
        raise AssertionError("应当抛出 ValueError")
    except ValueError as e:
        assert "时段格式" in str(e)
    try:
        compare_periods(mode="metric", period_after={"last_days": 30})
        raise AssertionError("mode=metric 缺 metric，应当抛出 ValueError")
    except ValueError as e:
        assert "metric" in str(e)
    try:
        compare_periods(mode="category", period_after={"last_days": 30}, entity="门店")
        raise AssertionError("应当抛出 ValueError")
    except ValueError as e:
        assert "会员编号" in str(e)
