"""rank 测试：排序方向、top_n、筛选条件、返回字段、隐私规则。"""

from member_agent.data import load_data
from member_agent.tools import rank


def test_会员表累计消费前5():
    """累计消费最高的前 5 位会员，与手工 pandas 排序一致。"""
    data = load_data()
    members = data["members"]
    result = rank(
        table="members",
        order_by={"field": "累计消费金额(元)", "direction": "desc"},
        top_n=5,
        return_fields=["会员编号", "累计消费金额(元)", "会员类型"],
    )
    expect = members.sort_values("累计消费金额(元)", ascending=False).head(5)
    assert list(result["rows"][i]["会员编号"] for i in range(5)) == list(expect["会员编号"])
    assert [row["名次"] for row in result["rows"]] == [1, 2, 3, 4, 5]
    # 参与排名总数与截断标记
    assert result["meta"]["row_count"] == len(members)
    assert result["meta"]["truncated"] is True


def test_升序最久未消费():
    """最近消费距今天数升序 = 最近刚消费的会员；降序取最久未消费。"""
    data = load_data()
    members = data["members"]
    result_asc = rank(
        table="members",
        order_by={"field": "最近消费距今天数", "direction": "asc"},
        top_n=3,
    )
    expect_asc = members.sort_values("最近消费距今天数").head(3)
    assert [row["会员编号"] for row in result_asc["rows"]] == list(expect_asc["会员编号"])

    result_desc = rank(
        table="members",
        order_by={"field": "最近消费距今天数", "direction": "desc"},
        top_n=3,
        filters=[{"field": "续费状态", "op": "eq", "value": "已流失"}],
    )
    lost = members[members["续费状态"] == "已流失"]
    expect_desc = lost.sort_values("最近消费距今天数", ascending=False).head(3)
    assert [row["会员编号"] for row in result_desc["rows"]] == list(expect_desc["会员编号"])
    assert result_desc["meta"]["row_count"] == len(lost)


def test_默认返回字段():
    """默认返回排序字段和会员编号，不返回手机号。"""
    result = rank(table="members", order_by={"field": "积分余额", "direction": "desc"})
    assert set(result["columns"]) == {"名次", "积分余额", "会员编号"}
    assert "手机号(脱敏)" not in result["columns"]


def test_订单表排名():
    """订单表按品类金额排名，默认返回订单编号和会员编号。"""
    data = load_data()
    orders = data["orders"]
    result = rank(table="orders", order_by={"field": "品类金额(元)", "direction": "desc"}, top_n=10)
    expect = orders.sort_values("品类金额(元)", ascending=False).head(10)
    assert [row["品类金额(元)"] for row in result["rows"]] == list(expect["品类金额(元)"])
    assert "订单编号" in result["columns"] and "会员编号" in result["columns"]


def test_明确要求才返回手机号():
    """隐私规则：显式传入 手机号(脱敏) 时才返回。"""
    result = rank(
        table="members",
        order_by={"field": "累计消费金额(元)", "direction": "desc"},
        top_n=5,
        return_fields=["会员编号", "手机号(脱敏)"],
    )
    assert "手机号(脱敏)" in result["columns"]


def test_参数校验():
    """top_n 超上限、方向错误、字段不存在时给出明确提示。"""
    try:
        rank(table="members", order_by={"field": "积分余额", "direction": "desc"}, top_n=101)
        raise AssertionError("应当抛出 ValueError")
    except ValueError as e:
        assert "top_n" in str(e)
    try:
        rank(table="members", order_by={"field": "积分余额", "direction": "降序"})
        raise AssertionError("应当抛出 ValueError")
    except ValueError as e:
        assert "direction" in str(e)
    try:
        rank(table="members", order_by={"field": "不存在字段", "direction": "desc"})
        raise AssertionError("应当抛出 ValueError")
    except ValueError as e:
        assert "排序字段不存在" in str(e)
