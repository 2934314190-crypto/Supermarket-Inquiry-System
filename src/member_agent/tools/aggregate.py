"""aggregate 汇总统计：求和、计数、均值、占比，可分组。

技术文档 5.2，适用"多少、各占多少、平均值是多少"。
"""

import pandas as pd

from member_agent.data import load_data
from member_agent.query import TABLES, _resolve_metric, apply_filters, build_result, compute_metrics

# 可加指标的聚合方式：分组时自动附带占比（均值类指标不可加，不算占比）
ADDITIVE_AGGS = {"sum", "nunique"}
# 分组结果展示上限，超出则截断并标记 truncated
MAX_GROUPS = 100


def _is_additive(table: str, metric) -> bool:
    """判断指标是否可加（分组占比只对可加指标计算）。"""
    m = _resolve_metric(table, metric)
    if m["type"] == "count_rows":
        return True
    if m["type"] == "unit_price":
        return False
    return m["agg"] in ADDITIVE_AGGS


def _round_value(value):
    """浮点数保留两位小数，整数原样返回。"""
    if isinstance(value, float):
        return round(value, 2)
    return value


def aggregate(table: str, metrics: list, group_by: list | None = None, filters: list | None = None) -> dict:
    """汇总统计：对指标求和、计数、算均值或占比，可按字段分组。

    Args:
        table: 数据表，members（会员表）或 orders（订单表）。
        metrics: 指标列表，可为预设指标名（订单表：消费金额、订单数、消费会员数、客单价；
            会员表：会员数、累计消费金额、平均客单价），或自定义 {"field": 字段名, "agg": 聚合方式}，
            聚合方式支持 sum、mean、median、min、max、nunique。可多个。
        group_by: 分组字段列表，可多个，默认不分组。订单表可用会员表带入字段（会员类型、所属门店等）。
        filters: 筛选条件列表，写法 [{"field": 字段名, "op": 运算符, "value": 值}]，
            多个条件之间是"并且"。不筛选用 None。
    """
    if table not in TABLES:
        raise ValueError(f"table 必须是 members 或 orders，收到：{table}")
    if not isinstance(metrics, list) or not metrics:
        raise ValueError("metrics 必须是非空的指标列表")
    if group_by is not None and not isinstance(group_by, list):
        group_by = [group_by]

    df = load_data()[table]
    filtered = apply_filters(df, filters)

    # 不分组：整表合计，一行结果
    if not group_by:
        values, fields_used, definitions = compute_metrics(filtered, table, metrics)
        values = {k: _round_value(v) for k, v in values.items()}
        result_df = pd.DataFrame([values])
        names = [_resolve_metric(table, m)["name"] for m in metrics]
        summary = f"{TABLES[table]}整体汇总 {'、'.join(names)}"
        return build_result(summary, result_df, table, fields_used, filters, 1, False, definitions)

    # 分组：校验分组字段
    for field in group_by:
        if field not in filtered.columns:
            raise ValueError(f"分组字段不存在：{field}")

    # 全体合计，供可加指标计算占比
    totals, metric_fields, base_definitions = compute_metrics(filtered, table, metrics)
    additive_names = [_resolve_metric(table, m)["name"] for m in metrics if _is_additive(table, m)]

    rows = []
    group_definitions = None
    for keys, gdf in filtered.groupby(group_by, dropna=False, sort=True):
        key = keys if isinstance(keys, tuple) else (keys,)
        values, _, group_definitions = compute_metrics(gdf, table, metrics)
        row = dict(zip(group_by, key))
        for name, v in values.items():
            row[name] = _round_value(v)
        for name in additive_names:
            total = totals.get(name)
            row[f"{name}_占比(%)"] = round(values[name] / total * 100, 2) if total else None
        rows.append(row)

    result_df = pd.DataFrame(rows)
    row_count = len(result_df)
    truncated = row_count > MAX_GROUPS
    display_df = result_df.head(MAX_GROUPS)

    names = [_resolve_metric(table, m)["name"] for m in metrics]
    definitions = base_definitions + (group_definitions or []) + ["占比 = 该组指标值 ÷ 全体合计 × 100%"]
    summary = f"{TABLES[table]}按{'、'.join(group_by)}分组统计 {'、'.join(names)}，共 {row_count} 组"
    return build_result(
        summary,
        display_df,
        table,
        group_by + metric_fields,
        filters,
        row_count,
        truncated,
        definitions,
    )
