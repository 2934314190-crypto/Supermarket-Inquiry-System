"""rank 排名：按某字段排序，取前 N 或后 N。

技术文档 5.2，适用"最高的 5 位、最久没来的 10 个人"。
"""

from member_agent.data import load_data
from member_agent.query import TABLES, apply_filters, build_result

# top_n 上限
MAX_TOP_N = 100


def _validate_order_by(order_by) -> tuple:
    """校验排序参数，返回 (字段, 方向)。"""
    if not isinstance(order_by, dict) or "field" not in order_by or "direction" not in order_by:
        raise ValueError('order_by 格式：{"field": 字段名, "direction": "desc" 或 "asc"}')
    field = order_by["field"]
    direction = order_by["direction"]
    if direction not in ("desc", "asc"):
        raise ValueError(f"direction 必须是 desc 或 asc，收到：{direction}")
    return field, direction


def rank(
    table: str,
    order_by: dict,
    top_n: int = 10,
    filters: list | None = None,
    return_fields: list | None = None,
) -> dict:
    """排名：按指定字段排序，返回前 N 名（或后 N 名）及参与排名的总数。

    Args:
        table: 数据表，members（会员表）或 orders（订单表）。
        order_by: 排序字段和方向，{"field": 字段名, "direction": "desc" 或 "asc"}，
            desc 从高到低，asc 从低到高。
        top_n: 返回名次条数，默认 10，最大 100。
        filters: 筛选条件列表，写法 [{"field": 字段名, "op": 运算符, "value": 值}]，
            多个条件之间是"并且"。不筛选用 None。
        return_fields: 返回哪些列。默认返回排序字段和会员编号（订单表另含订单编号）。
            需要看联系方式时才显式传入 手机号(脱敏)。
    """
    if table not in TABLES:
        raise ValueError(f"table 必须是 members 或 orders，收到：{table}")
    field, direction = _validate_order_by(order_by)
    if not isinstance(top_n, int) or not (1 <= top_n <= MAX_TOP_N):
        raise ValueError(f"top_n 取值 1~{MAX_TOP_N}，收到：{top_n}")

    df = load_data()[table]
    filtered = apply_filters(df, filters)
    if field not in filtered.columns:
        raise ValueError(f"排序字段不存在：{field}")

    total = len(filtered)
    ascending = direction == "asc"
    sorted_df = filtered.sort_values(field, ascending=ascending, na_position="last")

    if return_fields is None:
        id_fields = ["会员编号"] if table == "members" else ["订单编号", "会员编号"]
        return_fields = [field] + [f for f in id_fields if f != field]
    missing = [f for f in return_fields if f not in filtered.columns]
    if missing:
        raise ValueError(f"返回字段不存在：{missing}")

    display = sorted_df.head(top_n)[return_fields].copy()
    display.insert(0, "名次", range(1, len(display) + 1))

    direction_cn = "从高到低" if not ascending else "从低到高"
    summary = f"{TABLES[table]}按 {field} {direction_cn}排序的前 {len(display)} 名，参与排名共 {total} 条"
    definitions = [
        f"排名依据：{field} {'降序' if not ascending else '升序'}",
        f"返回前 {top_n} 名，参与排名总数 {total} 条不受 top_n 限制",
    ]
    fields_used = [field] + list(return_fields)
    return build_result(
        summary,
        display,
        table,
        fields_used,
        filters,
        total,
        total > top_n,
        definitions,
    )
