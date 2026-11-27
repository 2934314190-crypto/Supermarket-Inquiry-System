"""数据层：读取两张表和数据字典，计算派生字段，订单表关联会员表字段。

数据在进程内只加载一次（模块级缓存），加载结果直接供 query.py 和工具层使用。
"""

import json

import pandas as pd

from member_agent import config

# 快照日期，所有"距今天数"以此为基准
SNAPSHOT = pd.Timestamp(config.SNAPSHOT_DATE)

# 订单表从会员表带入的字段（技术文档 3.3）
MEMBER_FIELDS_FOR_ORDER = [
    "会员类型",
    "所属门店",
    "性别",
    "年龄段",
    "办卡渠道",
    "自动续费",
    "续费状态",
    "偏好品类",
]

# 模块级缓存：load_data 只执行一次，之后重复调用直接返回
_cache = None


def _derive_member_fields(members: pd.DataFrame) -> pd.DataFrame:
    """计算会员表派生字段（技术文档 3.3）。"""
    df = members.copy()
    # 最近消费距今天数 = 快照日期 - 最近消费日期（活跃、沉睡判断）
    df["最近消费距今天数"] = (SNAPSHOT - df["最近消费日期"]).dt.days
    # 到期剩余天数 = 会籍到期日 - 快照日期，负数表示已过期
    df["到期剩余天数"] = (df["会籍到期日"] - SNAPSHOT).dt.days
    # 入会天数 = 快照日期 - 入会日期
    df["入会天数"] = (SNAPSHOT - df["入会日期"]).dt.days
    # 年龄段：22-29、30-39、40-49、50 及以上
    bins = [21, 29, 39, 49, float("inf")]
    labels = ["22-29", "30-39", "40-49", "50及以上"]
    df["年龄段"] = pd.cut(df["年龄"], bins=bins, labels=labels, right=True)
    df["年龄段"] = df["年龄段"].astype(str)
    return df


def _derive_order_fields(orders: pd.DataFrame) -> pd.DataFrame:
    """计算订单表派生字段（技术文档 3.3）。"""
    df = orders.copy()
    # 距今天数 = 快照日期 - 订单日期（近 N 天消费）
    df["距今天数"] = (SNAPSHOT - df["订单日期"]).dt.days
    # 订单月份：年月字符串，用于月度汇总
    df["订单月份"] = df["订单日期"].dt.to_period("M").astype(str)
    # 星期：周一至周日（周末效应分析）
    weekday_names = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    df["星期"] = df["订单日期"].dt.day_of_week.map(lambda i: weekday_names[i])
    return df


def load_data() -> dict:
    """读取两张表和数据字典，计算派生字段并关联，返回带缓存的数据字典。

    返回：
        members：会员表 DataFrame（含派生字段）
        orders：订单表 DataFrame（含派生字段、会员表带入字段）
        dictionary：数据字典（dict，来自 data_dictionary.json）
    """
    global _cache
    if _cache is not None:
        return _cache

    # 两张表均为 utf-8-sig 编码，日期列直接解析为 Timestamp
    members = pd.read_csv(
        config.MEMBERS_CSV,
        encoding="utf-8-sig",
        parse_dates=["入会日期", "会籍到期日", "最近消费日期"],
    )
    orders = pd.read_csv(
        config.ORDERS_CSV,
        encoding="utf-8-sig",
        parse_dates=["订单日期"],
    )

    members = _derive_member_fields(members)
    orders = _derive_order_fields(orders)

    # 订单表关联会员表字段：按会员编号合并（技术文档 3.3）
    orders = orders.merge(
        members[["会员编号"] + MEMBER_FIELDS_FOR_ORDER],
        on="会员编号",
        how="left",
    )

    with open(config.DICTIONARY_JSON, encoding="utf-8") as f:
        dictionary = json.load(f)

    _cache = {"members": members, "orders": orders, "dictionary": dictionary}
    return _cache
