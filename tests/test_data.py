"""data.py 测试：数据规模、派生字段抽样核对、订单表关联。"""

import pandas as pd

from member_agent.data import load_data
from member_agent import config


def test_数据规模():
    """行数、订单数与数据字典一致。"""
    data = load_data()
    members, orders = data["members"], data["orders"]
    assert len(members) == 200
    assert len(orders) == 7055
    assert orders["订单编号"].nunique() == 3063


def test_会员表派生字段():
    """派生字段逐个会员抽样核对。"""
    data = load_data()
    members = data["members"]
    snapshot = pd.Timestamp(config.SNAPSHOT_DATE)

    # 全表核对：距今天数 = 快照日期 - 最近消费日期
    expect_days = (snapshot - members["最近消费日期"]).dt.days
    assert (members["最近消费距今天数"] == expect_days).all()

    # 全表核对：到期剩余天数 = 会籍到期日 - 快照日期，负数表示已过期
    expect_expire = (members["会籍到期日"] - snapshot).dt.days
    assert (members["到期剩余天数"] == expect_expire).all()

    # 全表核对：入会天数
    expect_join = (snapshot - members["入会日期"]).dt.days
    assert (members["入会天数"] == expect_join).all()

    # 年龄段：抽查边界值
    row29 = members[members["年龄"] == 29]
    assert (row29["年龄段"] == "22-29").all()
    row30 = members[members["年龄"] == 30]
    assert (row30["年龄段"] == "30-39").all()
    row50 = members[members["年龄"] == 50]
    assert (row50["年龄段"] == "50及以上").all()


def test_订单表派生字段():
    """距今天数、订单月份、星期核对。"""
    data = load_data()
    orders = data["orders"]
    snapshot = pd.Timestamp(config.SNAPSHOT_DATE)

    expect_days = (snapshot - orders["订单日期"]).dt.days
    assert (orders["距今天数"] == expect_days).all()

    # 订单月份格式为 YYYY-MM
    assert orders["订单月份"].str.match(r"^\d{4}-\d{2}$").all()

    # 星期与订单日期对应
    weekday_names = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    expect_weekday = orders["订单日期"].dt.day_of_week.map(lambda i: weekday_names[i])
    assert (orders["星期"] == expect_weekday).all()


def test_订单表关联会员字段():
    """会员表带入字段齐全且无空值，抽样核对。"""
    data = load_data()
    orders, members = data["orders"], data["members"]

    joined_fields = ["会员类型", "所属门店", "性别", "年龄段", "办卡渠道", "自动续费", "续费状态", "偏好品类"]
    for field in joined_fields:
        assert field in orders.columns
        assert orders[field].notna().all()

    # 抽一个会员核对：订单表的关联字段与会员表一致
    sample_id = members["会员编号"].iloc[0]
    member_row = members[members["会员编号"] == sample_id].iloc[0]
    order_rows = orders[orders["会员编号"] == sample_id]
    assert (order_rows["会员类型"] == member_row["会员类型"]).all()
    assert (order_rows["所属门店"] == member_row["所属门店"]).all()
    assert (order_rows["续费状态"] == member_row["续费状态"]).all()


def test_数据字典可读():
    """数据字典加载成功且包含两张表。"""
    data = load_data()
    tables = {t["表名"] for t in data["dictionary"]["表"]}
    assert tables == {"sams_members.csv", "sams_orders.csv"}
    assert data["dictionary"]["数据快照日期"] == "2026-11-27"
