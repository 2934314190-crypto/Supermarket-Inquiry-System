"""trend 时间趋势：按日、周、月出走势，自动计算环比和同比。

技术文档 5.2，适用"近几个月走势、每月变化、和去年同期比"。
只用订单表；没有数据的时段补 0，环比、同比数据不足时留空。
"""

import pandas as pd

from member_agent.data import SNAPSHOT, load_data
from member_agent.query import METRIC_DEFINITIONS, _resolve_metric, apply_filters, build_result

GRANULARITIES = {"day": "日", "week": "周", "month": "月"}
# 展示行数上限，超出则截断并标记 truncated
MAX_ROWS = 200


def _date_key(date: pd.Timestamp, granularity: str) -> str:
    """单个日期的期间键：日=YYYY-MM-DD，周=ISO 年-周（如 2026-W23），月=YYYY-MM。"""
    if granularity == "day":
        return date.strftime("%Y-%m-%d")
    if granularity == "week":
        iso = date.isocalendar()
        return f"{iso[0]}-W{iso[1]:02d}"
    return date.strftime("%Y-%m")


def _period_keys(series: pd.Series, granularity: str) -> pd.Series:
    """整列日期转期间键。"""
    return series.map(lambda d: _date_key(d, granularity))


def _range_keys(start: pd.Timestamp, end: pd.Timestamp, granularity: str) -> list:
    """起止范围内完整的期间列表 [(期间键, 代表日期)]，按时间升序，用于补 0。"""
    keys = []
    seen = set()
    for date in pd.date_range(start, end, freq="D"):
        key = _date_key(date, granularity)
        if key not in seen:
            seen.add(key)
            keys.append((key, date))
    return keys


def _shift_key(rep: pd.Timestamp, granularity: str, kind: str) -> str:
    """由代表日期推算上一期（prev）或去年同期（yoy）的期间键。"""
    if kind == "prev":
        if granularity == "month":
            rep = rep - pd.DateOffset(months=1)
        elif granularity == "week":
            rep = rep - pd.Timedelta(weeks=1)
        else:
            rep = rep - pd.Timedelta(days=1)
    else:  # yoy
        if granularity == "month":
            rep = rep - pd.DateOffset(years=1)
        elif granularity == "week":
            rep = rep - pd.Timedelta(weeks=52)
        else:
            rep = rep - pd.Timedelta(days=365)
    return _date_key(rep, granularity)


def _metric_series(df: pd.DataFrame, m: dict, keys: pd.Series) -> pd.Series:
    """按期间键向量计算指标值，索引为期间键。"""
    if m["type"] == "agg":
        return df.groupby(keys)[m["field"]].agg(m["agg"])
    if m["type"] == "count_rows":
        return df.groupby(keys).size()
    # unit_price：消费金额合计 ÷ 订单数合计
    amount = df.groupby(keys)["品类金额(元)"].sum()
    order_n = df.groupby(keys)["订单编号"].nunique()
    return amount / order_n


def _trend_rows(
    full_df: pd.DataFrame,
    ranged_df: pd.DataFrame,
    range_keys: list,
    granularity: str,
    m: dict,
    group_value: dict | None = None,
) -> list:
    """对一组数据（整体或某个分组）生成范围内每期的指标行。

    本期值用 ranged_df（限制在时间范围内，边界期只计范围内数据），
    环比、同比用 full_df 的完整历史序列，这样范围第一期的环比、同比也能算出来。
    """
    keys_full = _period_keys(full_df["订单日期"], granularity)
    metric_full = _metric_series(full_df, m, keys_full)
    keys_ranged = _period_keys(ranged_df["订单日期"], granularity)
    metric_ranged = _metric_series(ranged_df, m, keys_ranged)
    orders_ranged = ranged_df.groupby(keys_ranged)["订单编号"].nunique()

    rows = []
    for key, rep in range_keys:
        value = metric_ranged.get(key, 0)

        # 环比：上一期有数据且不为 0 才计算
        prev = metric_full.get(_shift_key(rep, granularity, "prev"))
        change_mom = round((value - prev) / prev * 100, 2) if prev else None
        # 同比：去年同期有数据且不为 0 才计算
        yoy = metric_full.get(_shift_key(rep, granularity, "yoy"))
        change_yoy = round((value - yoy) / yoy * 100, 2) if yoy else None

        row = {"时间段": key}
        if group_value:
            row.update(group_value)
        row[m["name"]] = round(value, 2) if isinstance(value, float) else int(value)
        if m["name"] != "订单数":
            row["订单数"] = int(orders_ranged.get(key, 0))
        row["环比变化率(%)"] = change_mom
        row["同比变化率(%)"] = change_yoy
        rows.append(row)
    return rows


def _total_row(ranged_df: pd.DataFrame, m: dict, group_value: dict) -> dict:
    """分组趋势的合计行：整个时间范围内该组的指标合计与订单数。"""
    if m["type"] == "agg":
        value = ranged_df[m["field"]].agg(m["agg"])
    elif m["type"] == "count_rows":
        value = len(ranged_df)
    else:  # unit_price
        order_n = ranged_df["订单编号"].nunique()
        value = ranged_df["品类金额(元)"].sum() / order_n if order_n else None
    row = {"时间段": "合计"}
    row.update(group_value)
    row[m["name"]] = round(value, 2) if isinstance(value, float) else int(value)
    if m["name"] != "订单数":
        row["订单数"] = int(ranged_df["订单编号"].nunique())
    row["环比变化率(%)"] = None
    row["同比变化率(%)"] = None
    return row


def trend(
    metric,
    granularity: str = "month",
    start_date: str | None = None,
    end_date: str | None = None,
    group_by: list | None = None,
    filters: list | None = None,
) -> dict:
    """时间趋势：按日、周、月统计指标走势，自动计算环比和同比变化率（百分比）。

    Args:
        metric: 预设指标名（消费金额、订单数、消费会员数、客单价），
            或自定义 {"field": 字段名, "agg": 聚合方式}。
        granularity: 时间粒度，day、week、month，默认 month。
        start_date / end_date: 起止日期，格式 YYYY-MM-DD。不填时默认：
            月粒度近 12 个月，周粒度近 12 周，日粒度近 30 天。
            指定时间范围请用这两个参数，不要用 filters 指定时间。
        group_by: 分组字段（一个），如 消费渠道、门店，分别看各组的走势。
        filters: 筛选条件列表，写法 [{"field": 字段名, "op": 运算符, "value": 值}]，
            多个条件之间是"并且"。不筛选用 None。
    """
    if granularity not in GRANULARITIES:
        raise ValueError(f"granularity 必须是 day、week、month，收到：{granularity}")
    if group_by is not None and not isinstance(group_by, list):
        group_by = [group_by]
    if group_by and len(group_by) > 1:
        raise ValueError("trend 只支持一个分组字段")

    # 只用订单表；_resolve_metric 会校验指标合法性（会员数等会员表指标会被拒绝）
    m = _resolve_metric("orders", metric)

    df = load_data()["orders"]
    filtered = apply_filters(df, filters)

    end = pd.Timestamp(end_date) if end_date else SNAPSHOT
    if start_date:
        start = pd.Timestamp(start_date)
    elif granularity == "month":
        start = (SNAPSHOT.to_period("M") - 11).start_time
    elif granularity == "week":
        # 近 12 周：从 11 周前所在周的周一开始，恰好覆盖 12 个周期间
        first_week_rep = SNAPSHOT - pd.Timedelta(weeks=11)
        start = first_week_rep - pd.Timedelta(days=first_week_rep.weekday())
    else:
        start = SNAPSHOT - pd.Timedelta(days=29)
    if start > end:
        raise ValueError(f"start_date 不能晚于 end_date：{start} > {end}")

    range_keys = _range_keys(start, end, granularity)
    # 时间范围内的数据，边界期（如起止日在月/周中间）只计范围内的数据
    ranged = filtered[(filtered["订单日期"] >= start) & (filtered["订单日期"] <= end)]

    if group_by:
        field = group_by[0]
        if field not in filtered.columns:
            raise ValueError(f"分组字段不存在：{field}")
        rows = []
        for group in sorted(ranged[field].dropna().unique()):
            gfull = filtered[filtered[field] == group]
            granged = ranged[ranged[field] == group]
            rows += _trend_rows(gfull, granged, range_keys, granularity, m, group_value={field: group})
            # 附合计行，对比类问题的合计数字直接来自函数返回
            if not granged.empty:
                rows.append(_total_row(granged, m, group_value={field: group}))
    else:
        rows = _trend_rows(filtered, ranged, range_keys, granularity, m)

    result_df = pd.DataFrame(rows)
    row_count = len(result_df)
    truncated = row_count > MAX_ROWS
    display_df = result_df.head(MAX_ROWS)

    # 时间范围写入生效条件，供过程展示
    time_filters = [
        {
            "field": "订单日期",
            "op": "between",
            "value": [start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")],
        }
    ]
    fields_used = ["订单日期", "订单编号"] + ([group_by[0]] if group_by else [])
    if m["type"] == "agg":
        fields_used.append(m["field"])
    elif m["type"] == "unit_price":
        fields_used += ["品类金额(元)"]

    definition = METRIC_DEFINITIONS.get(
        m["name"], f"{m['name']} = {m.get('field', '')} 按{m.get('agg', '')}聚合"
    )
    definitions = [
        definition,
        "环比变化率 = (本期值 − 上期值) ÷ 上期值 × 100%，上期无数据或为 0 时留空",
        "同比变化率 = (本期值 − 去年同期值) ÷ 去年同期值 × 100%，去年同期无数据或为 0 时留空",
        "没有数据的时段补 0",
    ]
    if group_by:
        definitions.append("分组时每组末尾附 合计 行，为该组整个时间范围内的指标合计与订单数合计")
    scope = f"按{group_by[0]}分组" if group_by else "整体"
    summary = (
        f"{scope}按{GRANULARITIES[granularity]}统计 {m['name']} 走势，"
        f"{start.strftime('%Y-%m-%d')} 至 {end.strftime('%Y-%m-%d')}"
    )
    return build_result(
        summary,
        display_df,
        "orders",
        fields_used,
        (filters or []) + time_filters,
        row_count,
        truncated,
        definitions,
    )
