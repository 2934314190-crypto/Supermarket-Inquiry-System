"""全局配置：数据路径、快照日期、模型配置。

密钥只从 .env 读取，不写入代码。
"""

import os
from pathlib import Path

# 项目根目录：src/member_agent/config.py 向上三级
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

# 数据文件路径（data/ 只读）
DATA_DIR = PROJECT_ROOT / "data"
MEMBERS_CSV = DATA_DIR / "sams_members.csv"
ORDERS_CSV = DATA_DIR / "sams_orders.csv"
DICTIONARY_JSON = DATA_DIR / "data_dictionary.json"

# 数据快照日期，所有相对时间（近 N 天、距今天数）以此为基准
SNAPSHOT_DATE = "2026-11-27"

# ---------- 模型配置（阶段三） ----------
# 读取 .env；.env 不存在时密钥为空，接入 Agent 前由用户补齐
try:
    from dotenv import load_dotenv

    load_dotenv(PROJECT_ROOT / ".env")
except ImportError:
    pass

# DeepSeek OpenAI 兼容接口（技术文档第 8 章）
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-flash")
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
