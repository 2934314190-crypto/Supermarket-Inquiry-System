"""filter_records 明细筛选：按条件列出记录。

技术文档 5.2，适用"名单、明细、有哪些人"。
"""

from member_agent.data import load_data
from member_agent.query import TABLES, apply_filters, build_result

# limit 上限
MAX_LIMIT = 100
# 隐私字段：默认不返回，明确要求时才返回
PRIVATE_FIELD = "手机号(脱敏)"


def filter_records(
    table: str,
    filters: list | None = None,
    return_fields: list | None = None,
    order_by: dict | None = None,
    limit: int = 20,
) -> dict:
    """明细筛选：按条件列出记录明细，返回符合条件的总数和是否截断。

    Args:
        table: 数据表，members（会员表）或 orders（订单表）。
        filters: 筛选条件列表，写法 [{"field": 字段名, "op": 运算符, "value": 值}]，
            多个条件之间是"并且"。不筛选用 None。
        return_fields: 返回哪些列，默认返回除 手机号(脱敏) 外的全部列；
            需要联系方式时才显式传入 手机号(脱敏)。
        order_by: 排序字段和方向，{"field": 字段名, "direction": "desc" 或 "asc"}。可不填。
        limit: 返回条数，默认 20，最大 100。符合条件的总数不受 limit 限制。
    """
    if table not in TABLES:
        raise ValueError(f"table 必须是 members 或 orders，收到：{table}")
    if not isinstance(limit, int) or not (1 <= limit <= MAX_LIMIT):
        raise ValueError(f"limit 取值 1~{MAX_LIMIT}，收到：{limit}")
    if order_by is not None:
        field, direction = order_by.get("field"), order_by.get("direction")
        if not field or direction not in ("desc", "asc"):
            raise ValueError('order_by 格式：{"field": 字段名, "direction": "desc" 或 "asc"}')

    df = load_data()[table]
    filtered = apply_filters(df, filters)

    if return_fields is None:
        return_fields = [c for c in filtered.columns if c != PRIVATE_FIELD]
    missing = [f for f in return_fields if f not in filtered.columns]
    if missing:
        raise ValueError(f"返回字段不存在：{missing}")

    if order_by is not None:
        filtered = filtered.sort_values(
            order_by["field"],
            ascending=order_by["direction"] == "asc",
            na_position="last",
        )

    total = len(filtered)
    display = filtered.head(limit)[return_fields]

    summary = f"筛选{TABLES[table]}记录，符合条件共 {total} 条，返回前 {len(display)} 条"
    definitions = [
        f"返回前 {limit} 条，符合条件的总数 {total} 条不受 limit 限制",
        f"{PRIVATE_FIELD} 默认不返回，明确要求看联系方式时才返回",
    ]
    filter_fields = [c["field"] for c in filters or []]
    return build_result(
        summary,
        display,
        table,
        filter_fields + list(return_fields),
        filters,
        total,
        total > limit,
        definitions,
    )
