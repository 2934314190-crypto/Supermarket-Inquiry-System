"""从 Agent 运行结果中提取查询过程，供界面展示。

技术文档 7.2：查询过程表格的列——步骤、函数、参数、数据表、涉及字段、
生效条件、返回行数；数据依据展示函数返回的原始表格。
"""

import json

from langchain_core.messages import AIMessage, ToolMessage

# 需要展示的查询过程列
TRACE_COLUMNS = ["步骤", "函数", "参数", "数据表", "涉及字段", "生效条件", "返回行数", "是否截断"]

# 运算符到可读符号的映射
_OP_SYMBOLS = {"eq": "＝", "neq": "≠", "gt": "＞", "gte": "≥", "lt": "＜", "lte": "≤"}


def _format_filters(filters: list) -> str:
    """把筛选条件转成可读文本，如"最近消费距今天数 ≤ 60 且 续费状态 ≠ 已流失"。"""
    if not filters:
        return "无"
    parts = []
    for cond in filters:
        field, op, value = cond.get("field"), cond.get("op"), cond.get("value")
        if op == "between":
            parts.append(f"{field} ∈ [{value[0]}, {value[1]}]")
        elif op == "in":
            parts.append(f"{field} ∈ {json.dumps(value, ensure_ascii=False)}")
        elif op == "not_in":
            parts.append(f"{field} ∉ {json.dumps(value, ensure_ascii=False)}")
        else:
            parts.append(f"{field} {_OP_SYMBOLS.get(op, op)} {value}")
    return " 且 ".join(parts)


def _parse_tool_result(content):
    """解析工具返回内容：dict 直接用，JSON 字符串尝试解析，失败返回 None。"""
    if isinstance(content, dict):
        return content
    if isinstance(content, str):
        try:
            parsed = json.loads(content)
            return parsed if isinstance(parsed, dict) else None
        except (json.JSONDecodeError, ValueError):
            return None
    return None


def extract_trace(messages: list) -> list:
    """提取每次函数调用的过程信息。

    messages 为一次 ask() 返回的全部消息。返回列表，每项一次调用：
    {"step": 步骤序号, "function": 函数名, "args": 完整参数文本,
     "table": 数据表, "fields": 涉及字段文本, "filters": 生效条件文本,
     "row_count": 返回行数, "truncated": 是否截断,
     "columns": 结果列, "rows": 结果行（供数据依据展示）}
    """
    # 第一遍：按 tool_call_id 收集工具返回
    results_by_id = {}
    for message in messages:
        if isinstance(message, ToolMessage):
            results_by_id[message.tool_call_id] = _parse_tool_result(message.content)

    # 第二遍：按调用顺序组装
    trace = []
    for message in messages:
        if not isinstance(message, AIMessage):
            continue
        for call in message.tool_calls or []:
            result = results_by_id.get(call.get("id"))
            meta = (result or {}).get("meta", {})
            trace.append(
                {
                    "step": len(trace) + 1,
                    "function": call.get("name", ""),
                    "args": json.dumps(call.get("args", {}), ensure_ascii=False, separators=(",", ":")),
                    "table": meta.get("table", "未知"),
                    "fields": "、".join(meta.get("fields_used", [])) or "—",
                    "filters": _format_filters(meta.get("filters_applied", [])),
                    "row_count": meta.get("row_count"),
                    "truncated": "是" if meta.get("truncated") else "否",
                    "columns": (result or {}).get("columns", []),
                    "rows": (result or {}).get("rows", []),
                }
            )
    return trace
