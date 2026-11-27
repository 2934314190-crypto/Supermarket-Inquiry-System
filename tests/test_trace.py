"""trace 测试：从运行消息中正确提取函数调用过程。"""

import json

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from member_agent.trace import extract_trace


def _fake_result():
    """模拟 aggregate 的统一返回结构。"""
    return {
        "summary": "订单表按门店分组统计 消费金额，共 2 组",
        "columns": ["门店", "消费金额"],
        "rows": [{"门店": "西湖店", "消费金额": 100.0}],
        "meta": {
            "table": "订单表",
            "fields_used": ["门店", "品类金额(元)"],
            "filters_applied": [{"field": "距今天数", "op": "lte", "value": 90}],
            "row_count": 2,
            "truncated": False,
            "definitions": ["消费金额 = 品类金额(元) 求和"],
        },
    }


def test_提取单次调用():
    """AIMessage 的 tool_calls 与 ToolMessage 的返回一一对应。"""
    messages = [
        HumanMessage(content="各门店近3个月消费金额"),
        AIMessage(
            content="",
            tool_calls=[{"name": "aggregate", "args": {"table": "orders", "metrics": ["消费金额"]}, "id": "call_1"}],
        ),
        ToolMessage(content=json.dumps(_fake_result(), ensure_ascii=False), tool_call_id="call_1"),
        AIMessage(content="最终回答"),
    ]
    trace = extract_trace(messages)
    assert len(trace) == 1
    item = trace[0]
    assert item["step"] == 1
    assert item["function"] == "aggregate"
    assert '"table"' in item["args"] and "orders" in item["args"]
    assert item["table"] == "订单表"
    assert "门店" in item["fields"] and "品类金额(元)" in item["fields"]
    assert "距今天数" in item["filters"]
    assert item["row_count"] == 2
    assert item["truncated"] == "否"
    assert item["columns"] == ["门店", "消费金额"]


def test_提取多次调用按顺序编号():
    """两次调用按顺序编号 1、2。"""
    messages = [
        AIMessage(content="", tool_calls=[{"name": "aggregate", "args": {"table": "members"}, "id": "c1"}]),
        ToolMessage(content=json.dumps(_fake_result(), ensure_ascii=False), tool_call_id="c1"),
        AIMessage(
            content="",
            tool_calls=[{"name": "filter_records", "args": {"table": "members", "limit": 20}, "id": "c2"}],
        ),
        # 返回内容同样为 JSON 字符串（工具节点会把 dict 返回序列化成字符串）
        ToolMessage(content=json.dumps(_fake_result(), ensure_ascii=False), tool_call_id="c2"),
    ]
    trace = extract_trace(messages)
    assert [t["step"] for t in trace] == [1, 2]
    assert [t["function"] for t in trace] == ["aggregate", "filter_records"]
    assert trace[1]["row_count"] == 2


def test_无调用返回空列表():
    """纯文本回答（如超范围问题）没有调用记录。"""
    messages = [HumanMessage(content="你好"), AIMessage(content="我可以帮你查会员数据。")]
    assert extract_trace(messages) == []


def test_返回内容解析失败不报错():
    """工具返回非 JSON 内容时，元信息留空但不抛异常。"""
    messages = [
        AIMessage(content="", tool_calls=[{"name": "aggregate", "args": {"table": "members"}, "id": "c1"}]),
        ToolMessage(content="原始文本返回", tool_call_id="c1"),
    ]
    trace = extract_trace(messages)
    assert len(trace) == 1
    assert trace[0]["function"] == "aggregate"
    assert trace[0]["table"] == "未知"
    assert trace[0]["columns"] == []
