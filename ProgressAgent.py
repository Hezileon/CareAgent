# ProgressAgent.py
import json
import sys
from datetime import date
from utils import client, PatientDataManager, load_care_plan, save_care_plan
from prompts import PROGRESS_CHECK_PROMPT

class ProgressAgent:
    def __init__(self, patient_id: str, careplan_id: str, current_date: date):
        self.patient_id = patient_id
        self.careplan_id = careplan_id
        self.current_date_str = str(current_date)
        self.db = PatientDataManager(patient_id, careplan_id)
        self.care_plan = load_care_plan(careplan_id)

    def run_progress_check(self):
        print("\n" + "="*50)
        print(f"CareAgent：进度监督与评估模式 (PlanID: {self.careplan_id})")
        print("="*50)

        if not self.care_plan:
            print(f"[错误] 未找到 Care Plan ({self.careplan_id})，无法评估进度。")
            return

        goals = self.care_plan.get("goals", [])
        if not goals:
            print("[错误] Care Plan 中没有定义具体的目标 (goals)。")
            return

        timeline = self.db.get_full_timeline()
        # 简单摘要 timeline，避免 token 溢出
        # 实际生产中可能只需要最近 N 条，或者由 RAG 检索相关记录
        # 这里为了演示，取最近 20 条记录作为上下文
        recent_timeline = timeline[-20:]
        timeline_summary = json.dumps(recent_timeline, ensure_ascii=False)

        prompt = PROGRESS_CHECK_PROMPT.format(
            current_date=self.current_date_str,
            goals=json.dumps(goals, ensure_ascii=False),
            timeline_summary=timeline_summary
        )

        print("[系统] 正在分析历史数据与目标达成情况...")
        
        try:
            if not client:
                 print("错误：LLM 客户端未初始化。")
                 return

            resp = client.chat.completions.create(
                model="qwen-plus",
                messages=[{"role": "user", "content": prompt}],
                response_format={"type": "json_object"}
            )
            result = json.loads(resp.choices[0].message.content)

            updated_goals = result.get("updated_goals", [])
            doctor_summary = result.get("doctor_summary", "")

            # 1. 更新 Care Plan
            if updated_goals:
                self.care_plan["goals"] = updated_goals
                self.care_plan["last_progress_check"] = self.current_date_str
                save_care_plan(self.care_plan, self.careplan_id)
                print("[成功] Care Plan 目标状态已更新。")

            # 2. 输出 summary 给医生
            print("\n" + "-"*30)
            print("【医生摘要 Doctor Summary】")
            print("-"*30)
            print(doctor_summary)
            print("-"*30)
            
            # 也可以保存这个 summary 到 logs 方便以后查看
            self.db.append_log(self.current_date_str, "PROGRESS_CHECK", doctor_summary)

        except Exception as e:
            print(f"[错误] 进度评估失败: {e}")

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python ProgressAgent.py <patient_id> <careplan_id>")
        sys.exit(1)
    agent = ProgressAgent(sys.argv[1], sys.argv[2], date.today())
    agent.run_progress_check()
