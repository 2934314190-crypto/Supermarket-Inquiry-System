"""filter_records 测试：演示问题口径（30 天内到期待续费名单）、隐私规则、截断。"""

from member_agent.data import load_data
from member_agent.tools import filter_records


def test_30天内到期待续费名单():
    """技术文档 5.2 示例：30 天内到期的待续费会员名单，总数不受 limit 限制。"""
    data = load_data()
    members = data["members"]
    result = filter_records(
        table="members",
        filters=[
            {"field": "续费状态", "op": "eq", "value": "待续费"},
            {"field": "到期剩余天数", "op": "lte", "value": 30},
        ],
        return_fields=["会员编号", "会员类型", "会籍到期日", "所属门店"],
    )
    expect = members[
        (members["续费状态"] == "待续费") & (members["到期剩余天数"] <= 30)
    ]
    assert result["meta"]["row_count"] == len(expect)
    for row in result["rows"]:
        assert row["会员编号"] in set(expect["会员编号"])
        assert row["会籍到期日"] in set(expect["会籍到期日"].dt.strftime("%Y-%m-%d"))
    assert set(result["columns"]) == {"会员编号", "会员类型", "会籍到期日", "所属门店"}


def test_默认字段不含手机号():
    """默认返回除手机号外的全部列；总数与截断标记正确。"""
    data = load_data()
    members = data["members"]
    result = filter_records(table="members", filters=[{"field": "会员类型", "op": "eq", "value": "卓越会员"}])
    expect = members[members["会员类型"] == "卓越会员"]
    assert "手机号(脱敏)" not in result["columns"]
    assert len(result["rows"]) == min(len(expect), 20)
    assert result["meta"]["row_count"] == len(expect)
    assert result["meta"]["truncated"] == (len(expect) > 20)


def test_排序和limit():
    """order_by 生效，limit 控制返回条数。"""
    data = load_data()
    members = data["members"]
    result = filter_records(
        table="members",
        filters=[{"field": "续费状态", "op": "eq", "value": "已流失"}],
        order_by={"field": "最近消费距今天数", "direction": "desc"},
        limit=5,
    )
    lost = members[members["续费状态"] == "已流失"]
    expect = lost.sort_values("最近消费距今天数", ascending=False).head(5)
    assert [row["会员编号"] for row in result["rows"]] == list(expect["会员编号"])
    assert result["meta"]["truncated"] is True


def test_订单表明细():
    """订单表明细筛选，可用会员表带入字段。"""
    data = load_data()
    orders = data["orders"]
    result = filter_records(
        table="orders",
        filters=[
            {"field": "订单日期", "op": "eq", "value": "2026-11-26"},
            {"field": "消费渠道", "op": "eq", "value": "线上前置仓"},
        ],
        limit=100,
    )
    expect = orders[(orders["订单日期"] == "2026-11-26") & (orders["消费渠道"] == "线上前置仓")]
    assert result["meta"]["row_count"] == len(expect)
    assert len(result["rows"]) == min(len(expect), 100)


def test_参数校验():
    """limit 超上限、返回字段不存在时给出明确提示。"""
    try:
        filter_records(table="members", limit=101)
        raise AssertionError("应当抛出 ValueError")
    except ValueError as e:
        assert "limit" in str(e)
    try:
        filter_records(table="members", return_fields=["不存在字段"])
        raise AssertionError("应当抛出 ValueError")
    except ValueError as e:
        assert "返回字段不存在" in str(e)
