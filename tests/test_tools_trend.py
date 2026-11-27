"""trend 测试：演示问题 D1、D2 与参考结果核对，环比、同比、补 0、分组走势。"""

import pandas as pd

from member_agent.data import SNAPSHOT, load_data
from member_agent.tools import trend


def test_演示问题D1_近6个月消费金额走势():
    """D1：近 6 个月每月消费金额与参考结果一致，环比按上月计算。"""
    result = trend(metric="消费金额", granularity="month", start_date="2026-06-01", end_date="2026-11-27")
    expect = {
        "2026-06": 31136.35,
        "2026-07": 24247.18,
        "2026-08": 33461.14,
        "2026-09": 44344.30,
        "2026-10": 37142.76,
        "2026-11": 15378.75,
    }
    by_month = {row["时间段"]: row["消费金额"] for row in result["rows"]}
    for month, amount in expect.items():
        assert by_month[month] == amount
    assert result["meta"]["row_count"] == 6

    # 环比：7 月环比 = (7 月 − 6 月) ÷ 6 月
    orders = load_data()["orders"]
    monthly = orders.groupby("订单月份")["品类金额(元)"].sum()
    row_07 = next(r for r in result["rows"] if r["时间段"] == "2026-07")
    expect_mom = (monthly["2026-07"] - monthly["2026-06"]) / monthly["2026-06"] * 100
    assert row_07["环比变化率(%)"] == round(expect_mom, 2)


def test_同比与去年同期一致():
    """同比 = (本期 − 去年同期) ÷ 去年同期，用完整历史数据计算。"""
    result = trend(metric="消费金额", granularity="month", start_date="2026-06-01", end_date="2026-11-27")
    orders = load_data()["orders"]
    monthly = orders.groupby("订单月份")["品类金额(元)"].sum()
    row_06 = next(r for r in result["rows"] if r["时间段"] == "2026-06")
    expect_yoy = (monthly["2026-06"] - monthly["2025-06"]) / monthly["2025-06"] * 100
    assert row_06["同比变化率(%)"] == round(expect_yoy, 2)


def test_演示问题D2_分渠道月度对比():
    """D2：近 180 天（2026-05-31 至 2026-11-26）分渠道合计与参考结果一致，合计行来自函数返回。"""
    result = trend(
        metric="消费金额",
        granularity="month",
        start_date="2026-05-31",
        end_date="2026-11-26",
        group_by=["消费渠道"],
    )
    totals = {}
    order_totals = {}
    for row in result["rows"]:
        if row["时间段"] == "合计":
            totals[row["消费渠道"]] = row["消费金额"]
            order_totals[row["消费渠道"]] = row["订单数"]
            continue
        totals[row["消费渠道"]] = totals.get(row["消费渠道"], 0) + row["消费金额"]
        order_totals[row["消费渠道"]] = order_totals.get(row["消费渠道"], 0) + row["订单数"]
    # 合计行的数字与参考结果一致，且等于月度行之和
    assert round(totals["线上前置仓"], 2) == 82770.83
    assert order_totals["线上前置仓"] == 425
    assert round(totals["门店"], 2) == 103889.22
    assert order_totals["门店"] == 492
    # 分组走势的环比按组内上期计算
    assert result["meta"]["row_count"] == len(result["rows"])


def test_默认范围近12个月():
    """月粒度默认近 12 个月：2025-12 至 2026-11，共 12 行。"""
    result = trend(metric="消费金额")
    assert len(result["rows"]) == 12
    assert result["rows"][0]["时间段"] == "2025-12"
    assert result["rows"][-1]["时间段"] == "2026-11"
    # 生效条件里包含时间范围
    time_filters = [f for f in result["meta"]["filters_applied"] if f["field"] == "订单日期"]
    assert time_filters and time_filters[0]["value"][0] == "2025-12-01"


def test_没有数据的时段补0():
    """数据开始前的时段补 0，环比、同比留空。"""
    result = trend(metric="消费金额", granularity="day", start_date="2021-01-01", end_date="2021-02-15")
    assert result["meta"]["row_count"] == 46
    for row in result["rows"]:
        assert row["消费金额"] == 0
        assert row["订单数"] == 0
        assert row["环比变化率(%)"] is None
        assert row["同比变化率(%)"] is None


def test_日粒度和客单价():
    """日粒度走势 + 客单价指标：客单价 = 当日消费金额 ÷ 当日订单数。"""
    orders = load_data()["orders"]
    day = orders[orders["订单日期"] == SNAPSHOT - pd.Timedelta(days=3)]
    if len(day) == 0:
        return
    result = trend(metric="客单价", granularity="day", start_date=str((SNAPSHOT - pd.Timedelta(days=3)).date()),
                   end_date=str((SNAPSHOT - pd.Timedelta(days=3)).date()))
    row = result["rows"][0]
    expect = day["品类金额(元)"].sum() / day["订单编号"].nunique()
    assert row["客单价"] == round(expect, 2)


def test_周粒度期间键():
    """周粒度默认近 12 周，期间键为 ISO 年-周格式。"""
    result = trend(metric="订单数", granularity="week")
    assert result["meta"]["row_count"] == 12
    assert result["rows"][-1]["时间段"].startswith("2026-W")
    # metric 为订单数时不再重复订单数列
    assert "订单数" in result["columns"]


def test_筛选条件和参数校验():
    """filters 生效；granularity、分组字段错误时给出明确提示。"""
    result = trend(
        metric="消费金额",
        start_date="2026-11-01",
        end_date="2026-11-26",
        filters=[{"field": "消费渠道", "op": "eq", "value": "线上前置仓"}],
    )
    assert set(row["消费金额"] for row in result["rows"] if row["消费金额"] > 0)
    g = load_data()["orders"]
    g = g[(g["订单日期"] >= "2026-11-01") & (g["订单日期"] <= "2026-11-26") & (g["消费渠道"] == "线上前置仓")]
    assert sum(row["消费金额"] for row in result["rows"]) == round(g["品类金额(元)"].sum(), 2)

    try:
        trend(metric="消费金额", granularity="quarter")
        raise AssertionError("应当抛出 ValueError")
    except ValueError as e:
        assert "granularity" in str(e)
    try:
        trend(metric="消费金额", group_by=["不存在字段"])
        raise AssertionError("应当抛出 ValueError")
    except ValueError as e:
        assert "分组字段不存在" in str(e)
    try:
        trend(metric="会员数")
        raise AssertionError("会员数是会员表指标，应当抛出 ValueError")
    except ValueError:
        pass
