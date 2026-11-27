"""查询底层：统一筛选条件解析、预设指标计算、统一返回结构。

技术文档 5.1 的实现，供 tools/ 下 5 个通用函数共用。
"""

import pandas as pd

from member_agent.data import load_data

# ---------- 表名映射 ----------

TABLES = {"members": "会员表", "orders": "订单表"}

# ---------- 预设指标（技术文档 5.1） ----------

# 算法用 (字段, 聚合方式) 描述；订单数、消费会员数为去重计数，单独处理
PRESET_METRICS = {
    "orders": {
        "消费金额": ("品类金额(元)", "sum"),
        "订单数": ("订单编号", "nunique"),
        "消费会员数": ("会员编号", "nunique"),
        "平均客单价": None,  # 整体层面 = 消费金额合计 / 订单数合计，单独计算
    },
    "members": {
        "会员数": None,  # 行数
        "累计消费金额": ("累计消费金额(元)", "sum"),
        "平均客单价": ("平均客单价(元)", "mean"),
    },
}

# 口径定义：写入返回结构 meta.definitions，供大模型做口径说明
METRIC_DEFINITIONS = {
    "消费金额": "消费金额 = 品类金额(元) 求和",
    "订单数": "订单数 = 订单编号 去重计数（不是行数）",
    "消费会员数": "消费会员数 = 会员编号 去重计数",
    "客单价": "客单价 = 消费金额合计 ÷ 订单数合计（整体口径）",
    "会员数": "会员数 = 会员表行数",
    "累计消费金额": "累计消费金额 = 累计消费金额(元) 求和",
    "平均客单价": "平均客单价 = 会员表 平均客单价(元) 字段（会员级口径，非订单均值）",
}

# 自定义指标支持的聚合方式
SUPPORTED_AGGS = ["sum", "mean", "median", "min", "max", "nunique"]
AGG_NAMES_CN = {
    "sum": "求和",
    "mean": "均值",
    "median": "中位数",
    "min": "最小值",
    "max": "最大值",
    "nunique": "去重计数",
}

# ---------- 筛选条件解析 ----------

_OPS = {"eq", "neq", "in", "not_in", "gt", "gte", "lt", "lte", "between"}


def _coerce_value(series: pd.Series, value):
    """把筛选值转换成与字段一致的类型：日期字段转 Timestamp，其余原样。"""
    if isinstance(value, list):
        return [_coerce_value(series, v) for v in value]
    if pd.api.types.is_datetime64_any_dtype(series) and isinstance(value, str):
        return pd.Timestamp(value)
    return value


def apply_filters(df: pd.DataFrame, filters: list | None) -> pd.DataFrame:
    """对 DataFrame 应用统一筛选条件，多个条件之间是"并且"的关系。

    filters: [{"field": 字段名, "op": 运算符, "value": 值}, ...]
        eq/neq 等于、不等于；in/not_in 属于、不属于；
        gt/gte/lt/lte 数值比较；between 在区间内（含两端，值为 [起, 止]）
    """
    if not filters:
        return df

    result = df
    for cond in filters:
        field = cond["field"]
        op = cond["op"]
        value = cond["value"]
        if op not in _OPS:
            raise ValueError(f"不支持的运算符：{op}，支持：{sorted(_OPS)}")
        if field not in result.columns:
            raise ValueError(f"字段不存在：{field}")

        series = result[field]
        value = _coerce_value(series, value)

        if op == "eq":
            mask = series == value
        elif op == "neq":
            mask = series != value
        elif op == "in":
            mask = series.isin(value)
        elif op == "not_in":
            mask = ~series.isin(value)
        elif op == "gt":
            mask = series > value
        elif op == "gte":
            mask = series >= value
        elif op == "lt":
            mask = series < value
        elif op == "lte":
            mask = series <= value
        else:  # between，含两端
            if not (isinstance(value, list) and len(value) == 2):
                raise ValueError(f"between 的值必须是 [起, 止] 两个元素：{field}")
            mask = (series >= value[0]) & (series <= value[1])

        result = result[mask]
    return result


# ---------- 指标计算 ----------


def _resolve_metric(table: str, metric) -> dict:
    """把单个指标解析成统一的内部表示。

    metric 可以是：
        预设指标名（字符串），如 "消费金额"
        自定义指标 {"field": 字段名, "agg": 聚合方式}
    """
    presets = PRESET_METRICS[table]
    if isinstance(metric, str):
        if metric == "客单价":
            # 客单价作为预设指标名时按整体口径计算，等价于 "平均客单价"（orders 表）
            if table != "orders":
                raise ValueError("指标「客单价」只适用于 orders 表；members 表请用「平均客单价」")
            return {"name": "客单价", "type": "unit_price"}
        if metric not in presets:
            raise ValueError(f"{table} 表不支持的预设指标：{metric}，可选：{list(presets)}")
        field_agg = presets[metric]
        if field_agg is None:
            # 会员数：行数
            return {"name": metric, "type": "count_rows"}
        field, agg = field_agg
        return {"name": metric, "type": "agg", "field": field, "agg": agg}
    if isinstance(metric, dict):
        field = metric.get("field")
        agg = metric.get("agg")
        if not field or not agg:
            raise ValueError(f"自定义指标格式：{{\"field\": 字段名, \"agg\": 聚合方式}}，收到：{metric}")
        if agg not in SUPPORTED_AGGS:
            raise ValueError(f"不支持的聚合方式：{agg}，支持：{SUPPORTED_AGGS}")
        return {"name": f"{field}_{agg}", "type": "agg", "field": field, "agg": agg}
    raise ValueError(f"无法识别的指标写法：{metric}")


def _agg_series(df: pd.DataFrame, field: str, agg: str) -> float:
    """对字段按聚合方式计算。"""
    if agg == "sum":
        return df[field].sum()
    if agg == "mean":
        return df[field].mean()
    if agg == "median":
        return df[field].median()
    if agg == "min":
        return df[field].min()
    if agg == "max":
        return df[field].max()
    if agg == "nunique":
        return df[field].nunique()
    raise ValueError(f"不支持的聚合方式：{agg}")


def compute_metrics(
    df: pd.DataFrame, table: str, metrics: list
) -> tuple[dict, list[str], list[str]]:
    """对筛选后的 DataFrame 计算指标（整体口径，不分组）。

    返回：(指标名 -> 值, 用到的字段, 口径定义列表)
    """
    values = {}
    fields_used = []
    definitions = []

    for metric in metrics:
        m = _resolve_metric(table, metric)
        name = m["name"]
        if m["type"] == "count_rows":
            values[name] = len(df)
            definitions.append(METRIC_DEFINITIONS[name])
        elif m["type"] == "agg":
            values[name] = _agg_series(df, m["field"], m["agg"])
            fields_used.append(m["field"])
            if name in METRIC_DEFINITIONS:
                definitions.append(METRIC_DEFINITIONS[name])
            else:
                definitions.append(f"{name} = {m['field']} 按 {AGG_NAMES_CN[m['agg']]}")
        else:  # unit_price：消费金额合计 ÷ 订单数合计
            amount = df["品类金额(元)"].sum()
            order_count = df["订单编号"].nunique()
            values[name] = amount / order_count if order_count else None
            fields_used += ["品类金额(元)", "订单编号"]
            definitions.append(METRIC_DEFINITIONS["客单价"])

    return values, fields_used, definitions


# ---------- 统一返回结构 ----------


def build_result(
    summary: str,
    df: pd.DataFrame,
    table: str,
    fields_used: list[str],
    filters_applied: list | None,
    row_count: int,
    truncated: bool,
    definitions: list[str],
) -> dict:
    """构造统一返回结构（技术文档 5.1）。

    df 为最终要展示的结果表；row_count 为符合条件的总数；truncated 标记是否截断。
    隐私规则：手机号(脱敏) 不会自动出现，仅当它确实在 df 中时才展示。
    """
    # DataFrame 序列化为列表字典，日期转字符串，便于大模型和界面直接使用
    display = df.copy()
    for col in display.columns:
        if pd.api.types.is_datetime64_any_dtype(display[col]):
            display[col] = display[col].dt.strftime("%Y-%m-%d")

    return {
        "summary": summary,
        "columns": list(display.columns),
        "rows": display.to_dict(orient="records"),
        "meta": {
            "table": TABLES[table],
            "fields_used": sorted(set(fields_used)),
            "filters_applied": filters_applied or [],
            "row_count": int(row_count),
            "truncated": bool(truncated),
            "definitions": definitions,
        },
    }
