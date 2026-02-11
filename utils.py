import os
import json
import time
from datetime import datetime
from openai import OpenAI

# ==========================================
# 1. 配置与 API 初始化
# ==========================================

# [修改点] 从环境变量获取 API Key，不再硬编码
# 请确保在终端运行 export DASHSCOPE_API_KEY="sk-..."
API_KEY = os.getenv("DASHSCOPE_API_KEY") 

BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"

# 初始化 OpenAI 客户端
try:
    client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
except Exception as e:
    print(f"[System Error] Failed to initialize OpenAI client: {e}")
    client = None

# 定义工作目录结构
WORKSPACE_DIR = "./workspace"
CONFIG_DIR = os.path.join(WORKSPACE_DIR, "config")       # 存放 Care Plans
DATA_DIR = os.path.join(WORKSPACE_DIR, "patient_data")   # 存放 Patient Profiles & Timelines
LOG_DIR = os.path.join(WORKSPACE_DIR, "logs")            # 存放每日对话日志

# 确保目录存在
for d in [WORKSPACE_DIR, CONFIG_DIR, DATA_DIR, LOG_DIR]:
    os.makedirs(d, exist_ok=True)

# ==========================================
# 2. Care Plan 管理函数
# ==========================================

def get_care_plan_path(careplan_id: str) -> str:
    """获取护理计划文件的完整路径"""
    return os.path.join(CONFIG_DIR, f"{careplan_id}.json")

def load_care_plan(careplan_id: str) -> dict:
    """读取护理计划 JSON，若不存在返回 {}"""
    path = get_care_plan_path(careplan_id)
    if not os.path.exists(path):
        return {}
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        print(f"[Error] Failed to load care plan {careplan_id}: {e}")
        return {}

def save_care_plan(plan_data: dict, careplan_id: str):
    """保存护理计划 JSON"""
    path = get_care_plan_path(careplan_id)
    try:
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(plan_data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[Error] Failed to save care plan {careplan_id}: {e}")

# ==========================================
# 3. 患者数据管理类 (PatientDataManager)
# ==========================================

class PatientDataManager:
    """
    负责管理单个患者的档案(Profile)、时间线(Timeline)和日志(Logs)。
    """
    def __init__(self, patient_id: str, careplan_id: str = None):
        self.patient_id = patient_id
        self.careplan_id = careplan_id
        
        # 数据文件路径：patient_data/{patient_id}.json
        self.data_path = os.path.join(DATA_DIR, f"{patient_id}.json")
        
        # 日志目录：logs/{patient_id}/
        self.patient_log_dir = os.path.join(LOG_DIR, patient_id)
        os.makedirs(self.patient_log_dir, exist_ok=True)

    def _load_data(self) -> dict:
        """内部方法：加载患者完整数据文件"""
        if not os.path.exists(self.data_path):
            # 初始化空结构
            return {
                "static_info": {},
                "state_snapshot": "",
                "timeline": [],
                "last_summarized_date": None
            }
        try:
            with open(self.data_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return {}

    def _save_data(self, data: dict):
        """内部方法：保存患者完整数据文件"""
        try:
            with open(self.data_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"[Error] Failed to save patient data: {e}")

    # --- Profile 相关 ---

    def load_profile(self) -> dict:
        """返回患者画像部分 (static_info, state_snapshot)"""
        data = self._load_data()
        return {
            "static_info": data.get("static_info", {}),
            "state_snapshot": data.get("state_snapshot", ""),
            "last_summarized_date": data.get("last_summarized_date")
        }

    def save_profile(self, profile_data: dict):
        """更新并保存患者画像部分"""
        data = self._load_data()
        # 更新字段
        if "static_info" in profile_data:
            data["static_info"] = profile_data["static_info"]
        if "state_snapshot" in profile_data:
            data["state_snapshot"] = profile_data["state_snapshot"]
        if "last_summarized_date" in profile_data:
            data["last_summarized_date"] = profile_data["last_summarized_date"]
        
        self._save_data(data)

    # --- Timeline 相关 ---

    def append_timeline_event(self, event: dict):
        """添加结构化事件到时间线"""
        data = self._load_data()
        if "timeline" not in data:
            data["timeline"] = []
        
        data["timeline"].append(event)
        self._save_data(data)

    def get_full_timeline(self) -> list:
        """获取完整时间线"""
        data = self._load_data()
        return data.get("timeline", [])

    def get_recent_timeline(self, limit: int = 5) -> list:
        """获取最近 N 条时间线记录"""
        timeline = self.get_full_timeline()
        return timeline[-limit:] if timeline else []

    # --- Log 相关 ---

    def append_log(self, date_str: str, role: str, content: str):
        """
        追加文本日志
        文件路径: logs/{patient_id}/{YYYY-MM-DD}.txt
        """
        log_file = os.path.join(self.patient_log_dir, f"{date_str}.txt")
        timestamp = datetime.now().strftime("%H:%M:%S")
        
        entry = f"[{timestamp}] [{role}]: {content}\n"
        
        try:
            with open(log_file, 'a', encoding='utf-8') as f:
                f.write(entry)
        except Exception as e:
            print(f"[Error] Failed to write log: {e}")

    def get_daily_logs(self, date_str: str) -> str:
        """读取指定日期的完整日志内容"""
        log_file = os.path.join(self.patient_log_dir, f"{date_str}.txt")
        if not os.path.exists(log_file):
            return ""
        try:
            with open(log_file, 'r', encoding='utf-8') as f:
                return f.read()
        except Exception:
            return ""