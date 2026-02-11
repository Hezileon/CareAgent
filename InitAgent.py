# InitAgent.py
import json
import sys
from utils import client, save_care_plan, get_care_plan_path
from prompts import DOCTOR_INIT_SYSTEM_PROMPT, PLAN_GENERATION_PROMPT

class DoctorInitAgent:
    """与医生多轮对话，收集信息并创建 Care Plan。"""
    def __init__(self, careplan_id: str):
        self.careplan_id = careplan_id
        self.history = [{"role": "system", "content": DOCTOR_INIT_SYSTEM_PROMPT}]

    def run(self, test_input: str = None):
        print("\n" + "="*50)
        print(f"CareAgent：临床配置模式 (PlanID: {self.careplan_id})")
        print("我将协助你为患者配置一个新的 Care Plan。")
        print("当你完成信息提供后，输入 'save' 或 'generate' 来生成并保存计划文件。")
        print("输入 'quit' 或 'exit' 可退出且不保存。")
        print("="*50 + "\n")

        # Setup test input queue if provided
        input_queue = []
        if test_input:
            # First turn: provided input. Second turn: generate/save.
            input_queue = [test_input, "generate"]

        # 初次问候（中文）
        greeting = self._chat_llm_text("你好，我们开始配置 Care Plan。请先告诉我：这个护理/管理项目的临床场景或方案名称是什么？")
        print(f"[助手]: {greeting}")
        self.history.append({"role": "assistant", "content": greeting})

        while True:
            try:
                if input_queue:
                    user_input = input_queue.pop(0)
                    print(f"\n[医生/护士] (Test): {user_input}")
                else:
                    user_input = input("\n[医生/护士]: ").strip()
                
                if not user_input:
                    continue
                
                if user_input.lower() in ['quit', 'exit']:
                    print("已退出配置，未保存。")
                    return

                self.history.append({"role": "user", "content": user_input})

                # 本地捕捉“保存”意图
                if user_input.lower() in ['save', 'generate', 'done']:
                    print("\n[系统] 正在根据对话历史生成 Care Plan...")
                    self._generate_and_save_plan()
                    break

                # 获取 AI 回复
                response = self._chat_llm_text()
                print(f"\n[助手]: {response}")
                self.history.append({"role": "assistant", "content": response})

            except KeyboardInterrupt:
                break
            except Exception as e:
                print(f"错误：{e}")
                break

    def _chat_llm_text(self, prompt=None):
        if not client:
             return "错误：LLM 客户端未初始化，无法生成回复。"
        
        msgs = self.history.copy()
        if prompt:
            # logic to inject prompt if needed
            pass
        
        try:
            resp = client.chat.completions.create(
                model="qwen-plus",
                messages=msgs
            )
            return resp.choices[0].message.content
        except Exception as e:
            return f"错误：{e}"

    def _generate_and_save_plan(self):
        if not client:
            print("错误：LLM 客户端未初始化。")
            return

        history_text = json.dumps(self.history, ensure_ascii=False)
        prompt = PLAN_GENERATION_PROMPT.format(history=history_text)
        
        try:
            resp = client.chat.completions.create(
                model="qwen-plus",
                messages=[{"role": "user", "content": prompt}],
                response_format={"type": "json_object"}
            )
            plan_json = json.loads(resp.choices[0].message.content)
            
            save_care_plan(plan_json, self.careplan_id)
            
            print(f"\n[成功] Care Plan 已保存至：{get_care_plan_path(self.careplan_id)}")
            print(json.dumps(plan_json, indent=2, ensure_ascii=False))

        except Exception as e:
            print(f"[错误] 生成 Care Plan 失败：{e}")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python InitAgent.py <careplan_id>")
        sys.exit(1)
    agent = DoctorInitAgent(sys.argv[1])
    agent.run()
