"""compare_periods 时段对比：对比前后两个时段，逐个会员（或逐个分组）计算变化。

技术文档 5.2，适用"哪些会员消费下滑了、哪些会员换了偏好品类"。
mode=metric 对比指标变化；mode=category 对比偏好品类迁移。
"""

import pandas as pd

from member_agent.data import SNAPSHOT, load_data
from member_agent.query import METRIC_DEFINITIONS, _resolve_metric, apply_filters, build_result

# 变化率绝对值不超过 10% 记为持平
FLAT_BAND = 0.1
DIRECTIONS = ("all", "up", "down")
MAX_LIMIT = 100


def _resolve_period(period: dict) -> tuple:
    """把时段参数解析成 (起, 止) Timestamp。

    支持 {"last_days": N}（快照日期往前 N 天到快照日期）
    和 {"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"}。
    """
    if not isinstance(period, dict):
        raise ValueError('时段格式：{"last_days": N} 或 {"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"}')
    if "last_days" in period:
        n = period["last_days"]
        if not isinstance(n, int) or n < 1:
            raise ValueError(f"last_days 必须是正整数，收到：{n}")
        return SNAPSHOT - pd.Timedelta(days=n), SNAPSHOT
    if "start" in period and "end" in period:
        start, end = pd.Timestamp(period["start"]), pd.Timestamp(period["end"])
        if start > end:
            raise ValueError(f"start 不能晚于 end：{period['start']} > {period['end']}")
        return start, end
    raise ValueError('时段格式：{"last_days": N} 或 {"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"}')


def _auto_before(a_start: pd.Timestamp, a_end: pd.Timestamp) -> tuple:
    """后一时段不指明前一时段时，自动取之前长度相同的时段。

    last_days 型后段为 [快照-N, 快照]，前段取 [快照-2N, 快照-N]，
    与技术文档 10.3 D3 的参考口径一致（前段为距今天数 90~180 天）。
    """
    if a_end == SNAPSHOT and (SNAPSHOT - a_start).days > 0:
        n = (SNAPSHOT - a_start).days
        return SNAPSHOT - pd.Timedelta(days=2 * n), SNAPSHOT - pd.Timedelta(days=n)
    # start/end 型：取之前紧邻的等长时段
    length = (a_end - a_start).days + 1
    return a_start - pd.Timedelta(days=length), a_start - pd.Timedelta(days=1)


def _fmt(date: pd.Timestamp) -> str:
    return date.strftime("%Y-%m-%d")


def _judge(rate: pd.Series, zero_before: pd.Series) -> pd.Series:
    """按变化率判断上升、持平、下降；前一时段无消费（前值为 0）视为上升。"""
    judgement = pd.Series(index=rate.index, dtype=object)
    judgement[zero_before] = "上升"
    rest = ~zero_before
    judgement[rest & (rate > FLAT_BAND)] = "上升"
    judgement[rest & (rate.abs() <= FLAT_BAND)] = "持平"
    judgement[rest & (rate < -FLAT_BAND)] = "下降"
    return judgement


def _metric_mode(filtered, m, entity, b_start, b_end, a_start, a_end, direction, threshold, limit) -> dict:
    """指标变化：每个单位的前值、后值、变化值、变化率。"""
    if entity not in filtered.columns:
        raise ValueError(f"对比单位字段不存在：{entity}")

    def period_value(window: pd.DataFrame) -> pd.Series:
        if m["type"] == "agg":
            return window.groupby(entity)[m["field"]].agg(m["agg"])
        # unit_price：消费金额合计 ÷ 订单数合计
        amount = window.groupby(entity)["品类金额(元)"].sum()
        order_n = window.groupby(entity)["订单编号"].nunique()
        return amount / order_n

    before_window = filtered[(filtered["订单日期"] >= b_start) & (filtered["订单日期"] <= b_end)]
    after_window = filtered[(filtered["订单日期"] >= a_start) & (filtered["订单日期"] <= a_end)]
    combined = pd.concat(
        [period_value(before_window).rename("前值"), period_value(after_window).rename("后值")],
        axis=1,
    ).fillna(0)
    combined = combined[(combined["前值"] > 0) | (combined["后值"] > 0)]

    zero_before = combined["前值"] <= 0
    rate = (combined["后值"] - combined["前值"]) / combined["前值"].where(~zero_before)
    judgement = _judge(rate, zero_before)

    # 方向筛选：up 上升、down 下降，阈值默认持平带边界 0.1
    if direction == "up":
        keep = zero_before | (rate > threshold)
    elif direction == "down":
        keep = rate < -threshold
    else:
        keep = pd.Series(True, index=combined.index)
    selected = combined[keep]
    row_count = len(selected)

    result_df = pd.DataFrame(
        {
            entity: selected.index,
            "前值": selected["前值"].round(2).values,
            "后值": selected["后值"].round(2).values,
            "变化值": (selected["后值"] - selected["前值"]).round(2).values,
            "变化率(%)": rate[keep].mul(100).round(2).values,
            "变化判断": judgement[keep].values,
        }
    )
    # 排序：下降按变化率从小到大，上升按从大到小，整体按变化幅度从大到小
    if direction == "down":
        result_df = result_df.sort_values("变化率(%)", na_position="last")
    elif direction == "up":
        result_df = result_df.sort_values("变化率(%)", ascending=False, na_position="last")
    else:
        result_df = result_df.assign(_abs=result_df["变化值"].abs()).sort_values("_abs", ascending=False).drop(columns="_abs")

    n_up = int((judgement == "上升").sum())
    n_flat = int((judgement == "持平").sum())
    n_down = int((judgement == "下降").sum())

    # NaN 统一转 None，便于序列化
    result_df = result_df.astype(object).where(pd.notnull(result_df), None)
    truncated = row_count > limit
    display_df = result_df.head(limit)

    if direction == "all":
        summary = (
            f"对比 {_fmt(b_start)}~{_fmt(b_end)} 与 {_fmt(a_start)}~{_fmt(a_end)} 的 {m['name']}："
            f"参与对比 {len(combined)} 个单位，上升 {n_up}、持平 {n_flat}、下降 {n_down}"
        )
    else:
        direction_cn = "上升" if direction == "up" else "下降"
        summary = (
            f"对比 {_fmt(b_start)}~{_fmt(b_end)} 与 {_fmt(a_start)}~{_fmt(a_end)} 的 {m['name']}："
            f"参与对比 {len(combined)} 个单位，上升 {n_up}、持平 {n_flat}、下降 {n_down}；"
            f"{direction_cn}超过 {threshold:.0%} 的共 {row_count} 个"
        )
    definitions = [
        METRIC_DEFINITIONS.get(m["name"], f"{m['name']} = {m.get('field', '')} 按{m.get('agg', '')}聚合"),
        "变化率 = (后值 − 前值) ÷ 前值；前一时段无消费（前值为 0）时变化率留空，视为上升",
        f"变化率绝对值不超过 {FLAT_BAND:.0%} 记为持平",
        f"前一时段 {_fmt(b_start)} 至 {_fmt(b_end)}，后一时段 {_fmt(a_start)} 至 {_fmt(a_end)}",
    ]
    fields_used = [entity, "订单日期"] + (["品类金额(元)", "订单编号"] if m["type"] == "unit_price" else [m["field"]])
    return {
        "display_df": display_df,
        "row_count": row_count,
        "truncated": truncated,
        "summary": summary,
        "definitions": definitions,
        "fields_used": fields_used,
    }


def _category_mode(filtered, b_start, b_end, a_start, a_end, limit) -> dict:
    """偏好品类迁移：每个会员前一时段的偏好品类、后一时的偏好品类、是否变化。"""
    def top_cat(window: pd.DataFrame) -> pd.Series:
        """时段内品类金额最大的品类（偏好品类按时段重算，不用会员表累计口径）。"""
        if window.empty:
            return pd.Series(dtype=object)
        sums = window.groupby(["会员编号", "品类"])["品类金额(元)"].sum().reset_index()
        idx = sums.groupby("会员编号")["品类金额(元)"].idxmax()
        return sums.loc[idx].set_index("会员编号")["品类"]

    before_cat = top_cat(filtered[(filtered["订单日期"] >= b_start) & (filtered["订单日期"] <= b_end)])
    after_cat = top_cat(filtered[(filtered["订单日期"] >= a_start) & (filtered["订单日期"] <= a_end)])
    joined = pd.concat(
        [before_cat.rename("前时段偏好品类"), after_cat.rename("后时段偏好品类")], axis=1
    ).dropna()
    compared = len(joined)
    changed = joined[joined["前时段偏好品类"] != joined["后时段偏好品类"]].copy()
    moved = len(changed)

    # 人数最多的迁移路径
    if moved:
        paths = changed.groupby(["前时段偏好品类", "后时段偏好品类"]).size().sort_values(ascending=False)
        top_path = paths.index[0]
        top_path_count = int(paths.iloc[0])
        path_text = f"{top_path[0]} → {top_path[1]}（{top_path_count} 人）"
    else:
        path_text = "无"

    changed = changed.sort_index().reset_index()
    changed["是否变化"] = "是"
    row_count = moved
    truncated = row_count > limit
    display_df = changed.head(limit)

    summary = (
        f"对比 {_fmt(b_start)}~{_fmt(b_end)} 与 {_fmt(a_start)}~{_fmt(a_end)} 的偏好品类："
        f"两段都有消费 {compared} 人，偏好变化 {moved} 人，最多迁移路径 {path_text}"
    )
    definitions = [
        "偏好品类 = 该时段内品类金额最大的品类（按时段重算，不用会员表的累计口径）",
        "偏好迁移 = 同一会员在前后两个时段的偏好品类不同，结果只列出发生迁移的会员",
        f"前一时段 {_fmt(b_start)} 至 {_fmt(b_end)}，后一时段 {_fmt(a_start)} 至 {_fmt(a_end)}",
    ]
    return {
        "display_df": display_df,
        "row_count": row_count,
        "truncated": truncated,
        "summary": summary,
        "definitions": definitions,
        "fields_used": ["会员编号", "品类", "品类金额(元)"],
    }


def compare_periods(
    mode: str,
    period_after: dict,
    period_before: dict | None = None,
    entity: str = "会员编号",
    metric=None,
    filters: list | None = None,
    direction: str = "all",
    threshold: float = FLAT_BAND,
    limit: int = 30,
) -> dict:
    """时段对比：对比前后两个时段，逐个会员（或逐个分组）计算变化。

    Args:
        mode: "metric" 指标变化；"category" 偏好品类迁移。
        period_after: 后一时段，{"last_days": N}（近 N 天）或 {"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"}。
        period_before: 前一时段，格式同上；不填时自动取后一时段之前、长度相同的时段。
        entity: 对比单位字段，默认 会员编号，也可以是 门店、会员类型 等（category 模式只支持会员编号）。
        metric: mode 为 metric 时必填，预设指标（消费金额、订单数、消费会员数、客单价）
            或自定义 {"field": 字段名, "agg": 聚合方式}。
        filters: 筛选条件列表，写法 [{"field": 字段名, "op": 运算符, "value": 值}]，
            多个条件之间是"并且"。不筛选用 None。
        direction: 筛选方向，all 全部、up 上升、down 下降，默认 all。
        threshold: 方向阈值，direction 为 up/down 时只保留变化率超过该阈值的单位，默认 0.1。
        limit: 返回条数，默认 30，最大 100。符合条件的总数不受 limit 限制。
    """
    if mode not in ("metric", "category"):
        raise ValueError('mode 必须是 "metric" 或 "category"')
    if direction not in DIRECTIONS:
        raise ValueError(f"direction 必须是 all、up、down，收到：{direction}")
    if not isinstance(limit, int) or not (1 <= limit <= MAX_LIMIT):
        raise ValueError(f"limit 取值 1~{MAX_LIMIT}，收到：{limit}")
    if not isinstance(threshold, (int, float)) or threshold <= 0:
        raise ValueError(f"threshold 必须是正数，收到：{threshold}")

    a_start, a_end = _resolve_period(period_after)
    if period_before is None:
        b_start, b_end = _auto_before(a_start, a_end)
    else:
        b_start, b_end = _resolve_period(period_before)

    df = load_data()["orders"]
    filtered = apply_filters(df, filters)

    if mode == "metric":
        if metric is None:
            raise ValueError('mode 为 metric 时必须传 metric，如 "消费金额"')
        m = _resolve_metric("orders", metric)
        if m["type"] == "count_rows":
            raise ValueError("会员数是会员表指标，不适用于订单表时段对比")
        outcome = _metric_mode(
            filtered, m, entity, b_start, b_end, a_start, a_end, direction, threshold, limit
        )
    else:
        if entity != "会员编号":
            raise ValueError("category 模式按会员编号对比偏好品类，不支持其他对比单位")
        outcome = _category_mode(filtered, b_start, b_end, a_start, a_end, limit)

    # 两段时段写入生效条件，供过程展示
    time_filters = [
        {"field": "订单日期(前时段)", "op": "between", "value": [_fmt(b_start), _fmt(b_end)]},
        {"field": "订单日期(后时段)", "op": "between", "value": [_fmt(a_start), _fmt(a_end)]},
    ]
    return build_result(
        outcome["summary"],
        outcome["display_df"],
        "orders",
        outcome["fields_used"],
        (filters or []) + time_filters,
        outcome["row_count"],
        outcome["truncated"],
        outcome["definitions"],
    )
