"""aggregate 测试：演示问题 D5、D6 与参考结果核对，占比、自定义指标、返回结构。"""

from member_agent.data import load_data
from member_agent.query import apply_filters
from member_agent.tools import aggregate


def test_演示问题D5_各门店近3个月消费金额():
    """D5：各门店近 3 个月消费金额与参考结果一致（按订单的下单门店统计）。"""
    result = aggregate(
        table="orders",
        metrics=["消费金额"],
        group_by=["门店"],
        filters=[{"field": "距今天数", "op": "lte", "value": 90}],
    )
    expect = {
        "西湖店": 24699.87,
        "滨江店": 24334.73,
        "萧山店": 21548.09,
        "钱塘店": 16325.30,
        "余杭店": 13617.48,
    }
    by_store = {row["门店"]: row["消费金额"] for row in result["rows"]}
    for store, amount in expect.items():
        assert by_store[store] == amount
    # 5 组，未截断，占比合计 100%
    assert result["meta"]["row_count"] == 5
    assert result["meta"]["truncated"] is False
    # 占比各自保留两位小数，合计允许 ±0.05 的舍入误差
    assert abs(sum(row["消费金额_占比(%)"] for row in result["rows"]) - 100) <= 0.05


def test_演示问题D6_沉睡未流失会员数():
    """D6：沉睡超过 60 天但还没流失的会员 52 人（有效 34、待续费 10、已续费 8）。"""
    result = aggregate(
        table="members",
        metrics=["会员数"],
        group_by=["续费状态"],
        filters=[
            {"field": "最近消费距今天数", "op": "gt", "value": 60},
            {"field": "续费状态", "op": "neq", "value": "已流失"},
        ],
    )
    by_status = {row["续费状态"]: row["会员数"] for row in result["rows"]}
    assert by_status == {"有效会员": 34, "待续费": 10, "已续费": 8}
    assert result["meta"]["row_count"] == 3


def test_不分组返回合计():
    """不分组时返回整体合计，一行结果，数值与手工 pandas 一致。"""
    data = load_data()
    members = data["members"]
    result = aggregate(table="members", metrics=["会员数", "累计消费金额", "平均客单价"])
    assert len(result["rows"]) == 1
    assert result["rows"][0]["会员数"] == len(members)
    assert result["rows"][0]["累计消费金额"] == round(members["累计消费金额(元)"].sum(), 2)
    assert result["rows"][0]["平均客单价"] == round(members["平均客单价(元)"].mean(), 2)


def test_分组客单价与手工一致():
    """分组客单价 = 各组消费金额合计 ÷ 各组订单数合计。"""
    data = load_data()
    orders = data["orders"]
    result = aggregate(table="orders", metrics=["客单价"], group_by=["消费渠道"])
    for row in result["rows"]:
        g = orders[orders["消费渠道"] == row["消费渠道"]]
        expect = g["品类金额(元)"].sum() / g["订单编号"].nunique()
        assert row["客单价"] == round(expect, 2)
    # 客单价是均值类指标，不附带占比
    assert "客单价_占比(%)" not in result["columns"]


def test_自定义指标和会员表带入字段():
    """订单表按会员表带入字段分组，配合自定义指标。"""
    data = load_data()
    orders = data["orders"]
    result = aggregate(
        table="orders",
        metrics=[{"field": "品类金额(元)", "agg": "median"}],
        group_by=["会员类型"],
    )
    for row in result["rows"]:
        g = orders[orders["会员类型"] == row["会员类型"]]
        assert row["品类金额(元)_median"] == round(g["品类金额(元)"].median(), 2)
    assert "年龄段" not in result["columns"]


def test_统一返回结构和字段登记():
    """meta 含数据表、涉及字段、生效条件、行数、截断、口径定义。"""
    result = aggregate(
        table="orders",
        metrics=["消费金额", "订单数"],
        group_by=["品类"],
        filters=[{"field": "距今天数", "op": "lte", "value": 30}],
    )
    meta = result["meta"]
    assert meta["table"] == "订单表"
    assert "品类" in meta["fields_used"] and "品类金额(元)" in meta["fields_used"]
    assert meta["filters_applied"] == [{"field": "距今天数", "op": "lte", "value": 30}]
    assert meta["row_count"] == len(result["rows"])
    assert isinstance(meta["truncated"], bool)
    assert len(meta["definitions"]) > 0
    assert result["summary"]


def test_参数错误提示():
    """表名、指标、分组字段错误时给出明确提示。"""
    try:
        aggregate(table="unknown", metrics=["会员数"])
        raise AssertionError("应当抛出 ValueError")
    except ValueError as e:
        assert "members 或 orders" in str(e)
    try:
        aggregate(table="members", metrics=[])
        raise AssertionError("应当抛出 ValueError")
    except ValueError as e:
        assert "metrics" in str(e)
    try:
        aggregate(table="members", metrics=["会员数"], group_by=["不存在字段"])
        raise AssertionError("应当抛出 ValueError")
    except ValueError as e:
        assert "分组字段不存在" in str(e)
