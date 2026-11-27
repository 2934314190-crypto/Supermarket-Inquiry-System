"""Streamlit 界面：对话流 + 查询过程折叠区 + 数据依据折叠区。

技术文档第 7 章：简单清晰，让用户看清结果是什么、过程怎么走的、数据从哪里来。
第一版只做表格，不做图表和流式输出。
"""

import pandas as pd
import streamlit as st

from member_agent import config
from member_agent.graph import ask, create_member_agent
from member_agent.trace import TRACE_COLUMNS, extract_trace

# 示例问题（技术文档 10.3 的演示问题）
EXAMPLE_QUESTIONS = [
    ("月度消费走势", "近 6 个月每个月的消费金额走势，环比如何"),
    ("各门店消费金额", "各门店近 3 个月的消费金额分别是多少"),
    ("消费下滑会员", "哪些会员近 90 天消费下滑超过 30%"),
    ("沉睡未流失会员", "沉睡超过 60 天但还没流失的会员有多少"),
    ("偏好品类变化", "下半年和上半年相比，哪些会员的偏好品类变了"),
]


@st.cache_resource
def get_agent():
    """Agent 进程内只创建一次（ask 无内部状态，可安全复用）。"""
    return create_member_agent()


def _render_answer(turn: dict) -> None:
    """渲染一轮回答：回答文本 + 查询过程折叠区 + 数据依据折叠区。"""
    st.markdown(turn["answer"])

    calls = turn["trace"]
    if not calls:
        return

    # 折叠区一：查询过程表格（技术文档 7.2 的列）
    with st.expander("查询过程", expanded=False):
        process_rows = [
            {col: call[key] for col, key in zip(
                TRACE_COLUMNS,
                ["step", "function", "args", "table", "fields", "filters", "row_count", "truncated"],
            )}
            for call in calls
        ]
        st.dataframe(
            pd.DataFrame(process_rows, columns=TRACE_COLUMNS),
            width="stretch",
            hide_index=True,
            column_config={
                "参数": st.column_config.Column(width=380),
                "涉及字段": st.column_config.Column(width=180),
                "生效条件": st.column_config.Column(width=300),
            },
        )

    # 折叠区二：数据依据（函数返回的原始表格）
    with st.expander("数据依据", expanded=False):
        for call in calls:
            st.caption(f"步骤 {call['step']}：{call['function']} 返回，共 {call['row_count']} 行")
            if call["rows"]:
                st.dataframe(pd.DataFrame(call["rows"], columns=call["columns"]),
                             width="stretch", hide_index=True)
            else:
                st.dataframe(pd.DataFrame(columns=call["columns"]),
                             width="stretch", hide_index=True)


def _render_turn(turn: dict) -> None:
    """渲染一轮完整对话：用户问题 + 回答。"""
    with st.chat_message("user"):
        st.markdown(turn["question"])
    with st.chat_message("assistant"):
        _render_answer(turn)


def render_page() -> None:
    """页面入口。"""
    st.set_page_config(page_title="会员数据查询", page_icon="🛒", layout="wide")
    st.title("连锁超市会员数据查询")
    st.caption(f"用自然语言查询会员数据，每个回答附查询过程、数据依据和口径说明。"
               f"数据快照日期：{config.SNAPSHOT_DATE}")

    if "turns" not in st.session_state:
        st.session_state.turns = []

    # 示例问题：点击即填入
    st.write("示例问题：")
    cols = st.columns(len(EXAMPLE_QUESTIONS))
    for col, (label, question) in zip(cols, EXAMPLE_QUESTIONS):
        if col.button(label, width="stretch"):
            st.session_state.pending_question = question

    # 渲染本次会话的全部问答
    for turn in st.session_state.turns:
        _render_turn(turn)

    # 处理新问题：输入框或示例按钮
    prompt = st.chat_input("输入你的问题，回车发送")
    pending = st.session_state.pop("pending_question", None)
    question = prompt or pending

    if question:
        with st.chat_message("user"):
            st.markdown(question)
        with st.chat_message("assistant"):
            with st.spinner("正在查询…"):
                try:
                    history = [
                        {"question": t["question"], "answer": t["answer"]}
                        for t in st.session_state.turns
                    ]
                    result = ask(get_agent(), question, history)
                    trace = extract_trace(result["messages"])
                except Exception as e:
                    st.error(f"查询失败：{e}\n\n请检查网络和 .env 中的密钥配置后重试。")
                    st.stop()
            turn = {"question": question, "answer": result["answer"], "trace": trace}
            st.session_state.turns.append(turn)
            _render_answer(turn)
