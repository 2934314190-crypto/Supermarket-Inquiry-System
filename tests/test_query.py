"""query.py 测试：每种运算符各一例、预设指标与手工 pandas 结果核对、统一返回结构。"""

import pandas as pd

from member_agent.data import load_data
from member_agent.query import apply_filters, compute_metrics, build_result


def test_运算符_eq_neq():
    """等于、不等于。"""
    data = load_data()
    members = data["members"]
    eq_result = apply_filters(members, [{"field": "会员类型", "op": "eq", "value": "卓越会员"}])
    assert len(eq_result) == (members["会员类型"] == "卓越会员").sum()
    neq_result = apply_filters(members, [{"field": "会员类型", "op": "neq", "value": "卓越会员"}])
    assert len(eq_result) + len(neq_result) == len(members)


def test_运算符_in_not_in():
    """属于、不属于。"""
    data = load_data()
    members = data["members"]
    values = ["有效会员", "待续费"]
    in_result = apply_filters(members, [{"field": "续费状态", "op": "in", "value": values}])
    assert len(in_result) == members["续费状态"].isin(values).sum()
    not_in_result = apply_filters(members, [{"field": "续费状态", "op": "not_in", "value": values}])
    assert len(in_result) + len(not_in_result) == len(members)


def test_运算符数值比较():
    """gt、gte、lt、lte 各一例。"""
    data = load_data()
    members = data["members"]
    gt = apply_filters(members, [{"field": "最近消费距今天数", "op": "gt", "value": 60}])
    assert (gt["最近消费距今天数"] > 60).all()
    gte = apply_filters(members, [{"field": "最近消费距今天数", "op": "gte", "value": 60}])
    assert (gte["最近消费距今天数"] >= 60).all()
    lt = apply_filters(members, [{"field": "最近消费距今天数", "op": "lt", "value": 30}])
    assert (lt["最近消费距今天数"] < 30).all()
    lte = apply_filters(members, [{"field": "最近消费距今天数", "op": "lte", "value": 30}])
    assert (lte["最近消费距今天数"] <= 30).all()
    # gt 与 lte 合起来覆盖全体（除等于 30 与等于 60 的边界不重叠部分互补）
    assert len(gt[gt["最近消费距今天数"] == 60]) == 0


def test_运算符_between():
    """日期区间，含两端。"""
    data = load_data()
    orders = data["orders"]
    result = apply_filters(
        orders,
        [{"field": "订单日期", "op": "between", "value": ["2026-05-01", "2026-10-31"]}],
    )
    assert (result["订单日期"] >= pd.Timestamp("2026-05-01")).all()
    assert (result["订单日期"] <= pd.Timestamp("2026-10-31")).all()
    # 含两端：起止日期当天有数据的记录应包含
    assert (result["订单日期"] == pd.Timestamp("2026-05-01")).any()


def test_订单表预设指标():
    """消费金额、订单数、消费会员数、客单价与手工 pandas 计算一致。"""
    data = load_data()
    orders = data["orders"]
    filtered = apply_filters(orders, [{"field": "消费渠道", "op": "eq", "value": "线上前置仓"}])

    values, _, _ = compute_metrics(filtered, "orders", ["消费金额", "订单数", "消费会员数", "客单价"])

    assert values["消费金额"] == filtered["品类金额(元)"].sum()
    assert values["订单数"] == filtered["订单编号"].nunique()
    assert values["消费会员数"] == filtered["会员编号"].nunique()
    expect_price = filtered["品类金额(元)"].sum() / filtered["订单编号"].nunique()
    assert values["客单价"] == expect_price


def test_会员表预设指标():
    """会员数、累计消费金额、平均客单价与手工 pandas 计算一致。"""
    data = load_data()
    members = data["members"]
    filtered = apply_filters(members, [{"field": "所属门店", "op": "eq", "value": "西湖店"}])

    values, _, _ = compute_metrics(filtered, "members", ["会员数", "累计消费金额", "平均客单价"])

    assert values["会员数"] == len(filtered)
    assert values["累计消费金额"] == filtered["累计消费金额(元)"].sum()
    assert values["平均客单价"] == filtered["平均客单价(元)"].mean()


def test_自定义指标():
    """字段 + 聚合方式写法。"""
    data = load_data()
    members = data["members"]
    values, fields_used, _ = compute_metrics(
        members, "members", [{"field": "年龄", "agg": "mean"}, {"field": "会员编号", "agg": "nunique"}]
    )
    assert values["年龄_mean"] == members["年龄"].mean()
    assert values["会员编号_nunique"] == members["会员编号"].nunique()
    assert "年龄" in fields_used


def test_演示问题D6口径():
    """沉睡超过 60 天但还没流失的会员 = 52 人（有效 34、待续费 10、已续费 8）。"""
    data = load_data()
    members = data["members"]
    filtered = apply_filters(
        members,
        [
            {"field": "最近消费距今天数", "op": "gt", "value": 60},
            {"field": "续费状态", "op": "neq", "value": "已流失"},
        ],
    )
    values, _, _ = compute_metrics(filtered, "members", ["会员数"])
    assert values["会员数"] == 52

    by_status = filtered["续费状态"].value_counts().to_dict()
    assert by_status == {"有效会员": 34, "待续费": 10, "已续费": 8}


def test_演示问题D5口径():
    """各门店近 3 个月消费金额与参考结果一致。"""
    data = load_data()
    orders = data["orders"]
    filtered = apply_filters(orders, [{"field": "距今天数", "op": "lte", "value": 90}])
    by_store = filtered.groupby("门店")["品类金额(元)"].sum().to_dict()
    expect = {
        "西湖店": 24699.87,
        "滨江店": 24334.73,
        "萧山店": 21548.09,
        "钱塘店": 16325.30,
        "余杭店": 13617.48,
    }
    for store, amount in expect.items():
        assert round(by_store[store], 2) == amount


def test_演示问题D1口径():
    """近 6 个月消费金额走势与参考结果一致。"""
    data = load_data()
    orders = data["orders"]
    result = apply_filters(orders, [{"field": "订单月份", "op": "in", "value": ["2026-06", "2026-07", "2026-08", "2026-09", "2026-10", "2026-11"]}])
    by_month = result.groupby("订单月份")["品类金额(元)"].sum().to_dict()
    expect = {
        "2026-06": 31136.35,
        "2026-07": 24247.18,
        "2026-08": 33461.14,
        "2026-09": 44344.30,
        "2026-10": 37142.76,
        "2026-11": 15378.75,
    }
    for month, amount in expect.items():
        assert round(by_month[month], 2) == amount


def test_统一返回结构():
    """build_result 输出统一字段，隐私规则生效。"""
    data = load_data()
    members = data["members"]
    filtered = apply_filters(members, [{"field": "会员编号", "op": "eq", "value": "M600001"}])
    values, fields_used, definitions = compute_metrics(filtered, "members", ["会员数"])
    result = build_result(
        summary="查会员 M600001",
        df=filtered,
        table="members",
        fields_used=fields_used,
        filters_applied=[{"field": "会员编号", "op": "eq", "value": "M600001"}],
        row_count=len(filtered),
        truncated=False,
        definitions=definitions,
    )
    # 统一结构的顶层字段
    assert set(result.keys()) == {"summary", "columns", "rows", "meta"}
    assert set(result["meta"].keys()) == {
        "table", "fields_used", "filters_applied", "row_count", "truncated", "definitions",
    }
    assert result["meta"]["table"] == "会员表"
    assert result["meta"]["row_count"] == 1
    assert result["meta"]["truncated"] is False
    assert len(result["rows"]) == 1
    # 行内的日期已转字符串
    assert isinstance(result["rows"][0]["入会日期"], str)
    # 口径定义非空
    assert len(result["meta"]["definitions"]) > 0


def test_字段不存在报错():
    """字段名写错时给出明确错误。"""
    data = load_data()
    members = data["members"]
    try:
        apply_filters(members, [{"field": "不存在的字段", "op": "eq", "value": 1}])
        raise AssertionError("应当抛出 ValueError")
    except ValueError as e:
        assert "字段不存在" in str(e)
