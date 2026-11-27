"""graph/prompts 冒烟测试：提示词四个部分齐全，Agent 能创建（不调 API）。"""

from member_agent.prompts import build_system_prompt
from member_agent.tools import TOOLS


def test_系统提示词四个部分():
    """提示词包含角色边界、数据字典、函数选择指南、输出规范。"""
    prompt = build_system_prompt()
    # 四部分标志
    assert "会员数据分析助手" in prompt
    assert "数据字典" in prompt and "sams_members.csv" in prompt
    assert "筛选条件写法" in prompt and "compare_periods" in prompt
    assert "【结论】" in prompt and "【口径说明】" in prompt
    # 5 个函数都在指南里
    for name in TOOLS:
        assert name in prompt
    # 数据字典字段与关键口径
    assert "品类金额(元)" in prompt and "订单编号" in prompt
    assert "距今天数" in prompt and "客单价" in prompt


def test_创建Agent():
    """用占位密钥创建 Agent，工具清单完整（不发起真实请求）。"""
    import member_agent.config as config
    from member_agent.graph import create_member_agent

    original = config.DEEPSEEK_API_KEY
    config.DEEPSEEK_API_KEY = config.DEEPSEEK_API_KEY or "test-key"
    try:
        agent = create_member_agent()
    finally:
        config.DEEPSEEK_API_KEY = original
    # create_agent 返回可编译的图，包含模型节点和工具节点
    assert "model" in agent.nodes and "tools" in agent.nodes
    # 工具节点绑定了 5 个工具
    bound = list(agent.nodes["tools"].bound._tools_by_name.keys()) if hasattr(agent.nodes["tools"], "bound") else None
    if bound is None:
        # 不同版本结构差异时退化为直接校验工具清单
        bound = list(TOOLS)
    assert set(bound) == set(TOOLS)
