"""程序入口：启动会员数据查询界面。

运行方式：在项目根目录执行  streamlit run app.py
"""

import sys
from pathlib import Path

# 让 app.py 能导入 src/ 下的 member_agent 包
SRC_DIR = Path(__file__).resolve().parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from member_agent.ui import render_page

render_page()
