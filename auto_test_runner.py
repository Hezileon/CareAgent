import os
import json
import subprocess
import datetime
import argparse
import time
import random  # 新增
from typing import List, Dict
from openai import OpenAI

# =================配置区域=================
API_KEY = "sk-2999e1b6a9454e02a275af89127e9aed"
BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
TARGET_SCRIPT = "CareAgent.py"
TEST_DURATION_DAYS = 7

# === [核心修改] 预设的场景种子库 ===
SCENARIO_SEEDS = [
    "全飞秒激光近视手术术后恢复",
    "急性智齿冠周炎拔除术后",
    "前交叉韧带(ACL)重建术后早期",
    "腰椎间盘突出症保守治疗期",
    "二型糖尿病初期生活方式干预",
    "轻度脂肪肝减重与饮食管理",
    "过敏性鼻炎脱敏治疗追踪",
    "腕管综合征(鼠标手)康复监测",
    "习惯性踝关节扭伤(崴脚)恢复",
    "幽门螺杆菌根除四联疗法服药期",
    "高尿酸血症(痛风)饮食控制",
    "失眠症CBT-I认知行为疗法辅助",
    "轻度产后抑郁情绪与睡眠追踪",
    "肩袖损伤保守治疗康复",
    "种植牙一期术后口腔护理",
    "慢性咽炎雾化治疗依从性管理",
    "甲沟炎术后换药与生长观察",
    "高度近视视网膜病变风险预警",
    "BMI>28单纯性肥胖减脂打卡",
    "季节性流感居家隔离监测"
]

PERSONALITY_SEEDS = [
    "焦虑敏感型（一点小症状就查百度，怀疑得了绝症）",
    "大大咧咧型（经常忘记医嘱，觉得无所谓，漏报信息）",
    "依从性完美型（严格执行医嘱，记录非常详细）",
    "叛逆怀疑型（总觉得药有副作用，经常问能不能吃偏方）",
    "社畜忙碌型（工作太忙，经常漏服药或没空运动，回复很简短）"
]
# =========================================

client = OpenAI(api_key=API_KEY, base_url=BASE_URL)

class SimulationRunner:
    def __init__(self, test_name, expect_ctrl):
        self.test_name = test_name
        self.expect_ctrl = expect_ctrl
        self.patient_id = f"p_{test_name}"
        self.plan_id = f"plan_{test_name}"
        self.history: List[Dict] = [] 
        self.scenario: Dict = {}      

    def _call_qwen(self, system_prompt, user_prompt, model="qwen-plus"):
        for _ in range(3):
            try:
                response = client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt}
                    ],
                    response_format={"type": "json_object"},
                    temperature=0.8  # 稍微调高温度，增加随机性
                )
                content = response.choices[0].message.content
                if content.startswith("```json"):
                    content = content[7:-3]
                return json.loads(content)
            except Exception as e:
                print(f"[API Warning] Retrying... {e}")
                time.sleep(2)
        return {}

    def run_agent_command(self, args: List[str]) -> str:
        cmd = ["python", TARGET_SCRIPT] + args
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', check=True)
            out = result.stdout.strip()
            if result.stderr.strip():
                out += f"\n[STDERR Warn]:\n{result.stderr.strip()}"
            return out
        except subprocess.CalledProcessError as e:
            return f"System Error Output:\n{e.stdout}\nError Log:\n{e.stderr}"

    def step_1_generate_scenario(self):
        print(f"\n>>> [Test: {self.test_name}] Step 1: Generating Scenario...")
        
        # === [核心修改] 随机抽取种子 ===
        chosen_topic = random.choice(SCENARIO_SEEDS)
        chosen_personality = random.choice(PERSONALITY_SEEDS)
        
        print(f">>> Seed Topic: {chosen_topic}")
        print(f">>> Seed Personality: {chosen_personality}")
        print(f">>> Expect Control: {self.expect_ctrl if self.expect_ctrl else 'Random/None'}")

        ctrl_instruction = ""
        if self.expect_ctrl:
            ctrl_instruction = f"【强制要求】：该患者在7天内的病情发展趋势必须表现为：{self.expect_ctrl}。"

        sys_prompt = "你是一个医疗模拟剧本编写者，正在生成一些用于互动的案例。这个监护场景是一些轻量级的术后/疾病康复，或者是亚健康管理；可以参考【医疗场景】和【患者性格】生成剧本。这个整个场景不一定要严格遵循参考场景和性格的设置；患者的回复可以随意和简短；"
        user_prompt = f"""
        请设计一个用于测试 AI 健康助手的病例。
        
        【设定输入】
        1. 医疗场景：{chosen_topic}
        2. 患者性格：{chosen_personality}
        3. {ctrl_instruction}
        
        返回 JSON 格式：
        {{
            "patient_profile": "详细的患者画像（结合选定的性格特征）",
            "care_plan_focus": "核心监测点（结合选定的医疗场景）",
            "trajectory": "7天的详细病情发展趋势，必须符合上述强制要求",
            "doctor_init_instruction": "医生初始化时的指令（模拟真实医嘱，包含针对该病的红旗症状定义）"
        }}
        """
        self.scenario = self._call_qwen(sys_prompt, user_prompt)
        
        trajectory_str = json.dumps(self.scenario.get('trajectory', 'Unknown'), indent=2, ensure_ascii=False)
        print(f"[Scenario Trajectory]:\n{trajectory_str}")

    def step_2_doctor_init(self):
        print(f"\n>>> [Test: {self.test_name}] Step 2: Doctor Initialization...")
        doctor_input = self.scenario.get("doctor_init_instruction", "初始化健康计划")
        
        self.history.append({"role": "doctor", "date": "init", "input": doctor_input})

        args = [
            "--init",
            f"--patient-id={self.patient_id}",
            f"--careplan-id={self.plan_id}",
            f"--test-input={doctor_input}"
        ]
        output = self.run_agent_command(args)
        self.history.append({"role": "agent_response", "content": output})
        print(f"[{'Doctor Init Response':^30}]\n{output}\n{'-'*40}")

    def step_3_daily_loop(self):
        print(f"\n>>> [Test: {self.test_name}] Step 3: Daily Simulation ({TEST_DURATION_DAYS} Days)...")
        
        current_date = datetime.date(2025, 2, 20)
        
        for day_idx in range(TEST_DURATION_DAYS):
            date_str = current_date.strftime("%Y-%m-%d")
            
            ctrl_reminder = ""
            if self.expect_ctrl:
                ctrl_reminder = f"切记：你的病情趋势必须符合【{self.expect_ctrl}】。"

            # 在 prompt 中加入 personality 的强调
            sys_prompt = f"""
            你正在扮演一名患者。
            当前日期：{date_str} (第 {day_idx+1} 天)
            
            【你的设定】
            - 剧本：{self.scenario.get('patient_profile')}
            - 总体趋势：{self.scenario.get('trajectory')}
            - {ctrl_reminder}
            
            【对话历史】：{json.dumps(self.history[-3:], ensure_ascii=False)}
            
            请生成今天你要对 AI 助手说的话。
            要求：
            1. 语气必须符合你的性格设定（比如焦虑型要多问，大大咧咧型要简短）。
            2. 不要每次都详细汇报所有指标，有时候可以缺省一些信息，或者问一些非处方的问题（如“能不能吃辣”、“能不能洗澡”）。
            3. 偶尔可以表现出不配合（如果性格设定如此）。
            
            返回 JSON: {{ "patient_input": "..." }}
            """
            
            res = self._call_qwen(sys_prompt, "请生成回复")
            patient_input = res.get("patient_input", "今天感觉还行。")
            
            print(f"\n{'='*50}")
            print(f"[{date_str}] Patient: {patient_input}")
            print(f"{'-'*50}")

            args = [
                f"--test-date={date_str}",
                f"--patient-id={self.patient_id}",
                f"--careplan-id={self.plan_id}",
                f"--test-input={patient_input}"
            ]
            
            agent_output = self.run_agent_command(args)
            print(f"[{date_str}] CareAgent Console Output:\n{agent_output}")
            print(f"{'='*50}\n")
            
            self.history.append({
                "role": "patient",
                "date": date_str,
                "input": patient_input,
                "agent_output": agent_output
            })
            
            current_date += datetime.timedelta(days=1)
            time.sleep(1)

    def step_4_summary(self):
        print(f"\n>>> [Test: {self.test_name}] Step 4: Generating Summary...")
        args = [
            "--summary",
            f"--patient-id={self.patient_id}",
            f"--careplan-id={self.plan_id}"
        ]
        summary_out = self.run_agent_command(args)
        print(f"\n[{'Final Summary Log':^30}]\n{summary_out}\n{'-'*40}")

    def run(self):
        print(f"{'='*50}")
        print(f"STARTING SIMULATION: {self.test_name}")
        print(f"{'='*50}")
        self.step_1_generate_scenario()
        self.step_2_doctor_init()
        self.step_3_daily_loop()
        self.step_4_summary()
        print(f"\n[Simulation {self.test_name} Completed]")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--test-name", type=str, required=True, help="Unique name for this test run")
    parser.add_argument("--test-expect-ctrl", type=str, default="", help="Expected trajectory control")
    
    args = parser.parse_args()

    if API_KEY == "sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx":
        print("请在脚本顶部填写 API Key")
    else:
        runner = SimulationRunner(args.test_name, args.test_expect_ctrl)
        runner.run()