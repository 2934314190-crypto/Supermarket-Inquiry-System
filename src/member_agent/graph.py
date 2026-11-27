"""创建会员数据查询 Agent，并提供单轮提问入口。

技术文档第 6 章：单个 Agent + 工具调用循环（LangGraph 官方封装的 create_agent），
温度 0，关闭思考模式，最多 5 轮函数调用，对话历史保留最近 5 轮。
"""

from langchain.agents import create_agent
from langchain_core.messages import AIMessage, HumanMessage
from langchain_openai import ChatOpenAI
from langgraph.errors import GraphRecursionError

from member_agent import config
from member_agent.prompts import build_system_prompt
from member_agent.tools import TOOLS

# 最多 5 轮函数调用；每轮占模型节点 + 工具节点两个执行步，外加最后一步生成回答
MAX_TOOL_ROUNDS = 5
RECURSION_LIMIT = MAX_TOOL_ROUNDS * 2 + 2

# 对话历史保留最近 5 轮（一轮 = 一问一答）
HISTORY_ROUNDS = 5


def create_member_agent():
    """创建查询 Agent。

    模型接入见技术文档第 8 章：DeepSeek 的 OpenAI 兼容接口，
    密钥、地址、模型名都在 config 中（来自 .env）。
    """
    model = ChatOpenAI(
        model=config.DEEPSEEK_MODEL,
        api_key=config.DEEPSEEK_API_KEY,
        base_url=config.DEEPSEEK_BASE_URL,
        temperature=0,
        extra_body={"thinking": {"type": "disabled"}},  # 关闭思考模式（技术文档 Q2）
    )
    return create_agent(
        model=model,
        tools=list(TOOLS.values()),
        system_prompt=build_system_prompt(),
    )


def _to_text(content) -> str:
    """消息内容统一转成文本（兼容内容块列表形式）。"""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            block.get("text", "") for block in content if isinstance(block, dict)
        )
    return str(content)


def ask(agent, question: str, history: list | None = None) -> dict:
    """向 Agent 提一个问题。

    history: 之前的对话，[{"question": 问题, "answer": 回答}, ...]，
        只携带最近 HISTORY_ROUNDS 轮，支持"那这些人里……"这类追问。
    返回 {"answer": 回答文本, "messages": 本次运行的全部消息（阶段四从中提取查询过程）}。
    """
    messages = []
    for turn in (history or [])[-HISTORY_ROUNDS:]:
        messages.append(HumanMessage(content=turn["question"]))
        messages.append(AIMessage(content=turn["answer"]))
    messages.append(HumanMessage(content=question))

    try:
        result = agent.invoke(
            {"messages": messages},
            {"recursion_limit": RECURSION_LIMIT},
        )
    except GraphRecursionError:
        return {
            "answer": "抱歉，这个问题需要的查询步骤过多，未能完成。请把问题拆小一些再问。",
            "messages": [],
        }

    run_messages = result["messages"]
    return {"answer": _to_text(run_messages[-1].content), "messages": run_messages}
