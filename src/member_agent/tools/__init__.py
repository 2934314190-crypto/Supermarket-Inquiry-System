"""工具层：5 个通用函数的工具清单。

阶段二为纯函数实现，统一返回结构见 query.build_result；
阶段三接入 Agent 时用 LangChain @tool 装饰器按此清单注册。
"""

from member_agent.tools.aggregate import aggregate
from member_agent.tools.compare_periods import compare_periods
from member_agent.tools.filter_records import filter_records
from member_agent.tools.rank import rank
from member_agent.tools.trend import trend

# 工具清单：函数名 → 函数
TOOLS = {
    "aggregate": aggregate,
    "trend": trend,
    "rank": rank,
    "filter_records": filter_records,
    "compare_periods": compare_periods,
}

__all__ = list(TOOLS)
