import os
import json
import argparse
import sys
from datetime import datetime, date
from typing import List, Dict, Any, Optional

# Import shared utilities and prompts
from utils import (
    client, 
    PatientDataManager, 
    load_care_plan, 
    API_KEY
)
from prompts import (
    CARE_TRACK_SYSTEM_PROMPT_TEMPLATE, 
    SUMMARIZATION_PROMPT, 
    BOOTSTRAP_GUIDANCE_SYSTEM
)
from InitAgent import DoctorInitAgent
from ProgressAgent import ProgressAgent

# ==========================================
# Agent Logic Layer (Interaction)
# ==========================================

class CareAgent:
    def __init__(self, patient_id: str, careplan_id: str, current_date: date):
        self.patient_id = patient_id
        self.careplan_id = careplan_id
        self.db = PatientDataManager(patient_id, careplan_id)
        self.profile = self.db.load_profile()
        self.current_date_str = str(current_date)
        
        # Load Care Plan
        self.care_plan = load_care_plan(careplan_id)
        
        # Session State
        self.session_history = [] 

    def _call_llm(self, messages, json_mode=True):
        if not client:
             return {"patient_facing_reply": "Error: LLM not available."} if json_mode else "Error"

        try:
            resp = client.chat.completions.create(
                model="qwen-plus", 
                messages=messages,
                response_format={"type": "json_object"} if json_mode else None
            )
            content = resp.choices[0].message.content
            if json_mode:
                return json.loads(content)
            return content
        except Exception as e:
            print(f"[LLM Error] {e}")
            return {} if json_mode else "System Error"

    def bootstrap_guidance(self) -> Dict[str, Any]:
        """Generate guidance message based on current context."""
        has_care_plan = bool(self.care_plan)
        
        # Simple summary of plan
        care_plan_summary = "No Plan"
        if has_care_plan:
            prog = self.care_plan.get("program_name", "Unknown")
            stage = self.care_plan.get("stage", "Unknown")
            care_plan_summary = f"{prog} ({stage})"
        
        static_info = self.profile.get("static_info", {}) or {}
        patient_static_info_present = bool(static_info)
        
        state_snapshot = self.profile.get("state_snapshot", "") or ""
        recent_records = self.db.get_recent_timeline(3)
        
        recent_records_str = json.dumps(recent_records, ensure_ascii=False)
        # Limit token usage for recent records in bootstrap
        if len(recent_records_str) > 2000:
            recent_records_str = recent_records_str[:2000] + "...(truncated)"

        prompt = BOOTSTRAP_GUIDANCE_SYSTEM.format(
            has_care_plan=has_care_plan,
            care_plan_summary=care_plan_summary,
            patient_static_info_present=patient_static_info_present,
            patient_static_info=json.dumps(static_info, ensure_ascii=False),
            state_snapshot=state_snapshot,
            recent_records=recent_records_str,
            current_date=self.current_date_str
        )
        
        return self._call_llm([{"role": "system", "content": prompt}], json_mode=True)

    def handle_command(self, cmd: str) -> Optional[str]:
        """Handle slash commands."""
        if cmd == "/status":
            snap = self.profile.get("state_snapshot", "无状态")
            return f"当前状态快照:\n{snap}"
        if cmd == "/plan":
            if not self.care_plan: return "暂无护理计划"
            goals = self.care_plan.get("goals", [])
            return f"目标: {json.dumps(goals, ensure_ascii=False, indent=2)}"
        return None

    def chat(self, user_input: str) -> str:
        # Check command
        if user_input.startswith("/"):
            cmd_resp = self.handle_command(user_input)
            if cmd_resp:
                return cmd_resp

        # 1. Log User Input
        self.db.append_log(self.current_date_str, "Patient", user_input)
        
        # 2. Prepare Context
        state_snapshot = self.profile.get("state_snapshot", "")
        recent_records = self.db.get_recent_timeline(3)
        
        system_prompt = CARE_TRACK_SYSTEM_PROMPT_TEMPLATE.format(
            patient_profile=json.dumps(self.profile.get("static_info", {})),
            care_plan=json.dumps(self.care_plan),
            state_snapshot=state_snapshot,
            recent_records=json.dumps(recent_records),
            current_date=str(self.current_date_str)
        )

        # 3. Build Messages
        messages = [{"role": "system", "content": system_prompt}]
        messages.extend(self.session_history)
        messages.append({"role": "user", "content": user_input})

        # 4. Call LLM
        print(" -> CareTrack Agent processing...")
        response_data = self._call_llm(messages, json_mode=True)
        
        # 5. Process Response
        reply = response_data.get("patient_facing_reply", "I'm having trouble processing that.")
        triage = response_data.get("triage_decision", "ANSWER")
        structured_update = response_data.get("structured_update", {})

        # 6. Update Timeline
        if structured_update and (structured_update.get("checkin_metrics") or structured_update.get("symptoms")):
            event = {
                "date": self.current_date_str,
                "data": structured_update
            }
            self.db.append_timeline_event(event)

        # 7. Update Session History
        self.session_history.append({"role": "user", "content": user_input})
        self.session_history.append({"role": "assistant", "content": reply})

        # Log
        self.db.append_log(self.current_date_str, "Assistant", f"[{triage}] {reply}")

        return reply

    def daily_summary_job(self):
        """Run at the end of the session."""
        print(f"\n[System] Generating Daily Summary for {self.current_date_str}...")
        
        logs = self.db.get_daily_logs(self.current_date_str)
        if not logs:
            print(" -> No logs to summarize.")
            return

        state_snapshot = self.profile.get("state_snapshot", "")
        
        prompt = SUMMARIZATION_PROMPT.format(
            state_snapshot=state_snapshot,
            daily_logs=logs
        )
        
        result = self._call_llm([{"role": "system", "content": prompt}], json_mode=True)
        
        daily_summary = result.get("daily_summary")
        new_snapshot = result.get("new_state_snapshot")
        alerts = result.get("alerts", [])

        if daily_summary:
            summary_entry = f"=== DAILY SUMMARY ===\n{daily_summary}\nALERTS: {alerts}\n"
            self.db.append_log(self.current_date_str, "SYSTEM_SUMMARY", summary_entry)
            print(f" -> Summary generated.")

        if new_snapshot:
            self.profile["state_snapshot"] = new_snapshot
            self.profile["last_summarized_date"] = self.current_date_str
            self.db.save_profile(self.profile)
            print(" -> User Profile (State Snapshot) Updated.")

# ==========================================
# Main Application
# ==========================================

def main():
    parser = argparse.ArgumentParser(description="CareAgent - AI Health Assistant")
    parser.add_argument("--test-date", type=str, help="Manually set date (YYYY-MM-DD)")
    parser.add_argument("--init", action="store_true", help="Launch Doctor Initialization Mode")
    parser.add_argument("--summary", action="store_true", help="Generate Progress Summary for Doctor (using ProgressAgent)")
    parser.add_argument("--patient-id", type=str, required=True, help="Patient ID (e.g., patient_001)")
    parser.add_argument("--careplan-id", type=str, required=True, help="Care Plan ID (e.g., plan_001)")
    parser.add_argument("--test-input", type=str, help="Simulate user input for testing (auto-completes session)")
    args = parser.parse_args()

    # Determine Date
    if args.test_date:
        try:
            current_date = datetime.strptime(args.test_date, "%Y-%m-%d").date()
            print(f"[System] Running in TEST MODE. Date: {current_date}")
        except ValueError:
            print("Invalid date format. Use YYYY-MM-DD.")
            return
    else:
        current_date = date.today()
        print(f"[System] System Date: {current_date}")
    
    patient_id = args.patient_id
    careplan_id = args.careplan_id

    # --init Task
    if args.init:
        try:
            init_agent = DoctorInitAgent(careplan_id)
            init_agent.run(test_input=args.test_input)
        except KeyboardInterrupt:
            print("\nSetup aborted.")
        return

    # --summary Task
    if args.summary:
        try:
            progress_agent = ProgressAgent(patient_id, careplan_id, current_date)
            progress_agent.run_progress_check()
        except KeyboardInterrupt:
            print("\nSummary aborted.")
        return

    # Normal Interaction Mode
    agent = CareAgent(patient_id, careplan_id, current_date)

    print("\n" + "="*40)
    print(f"      CareAgent Application (ID: {patient_id})")
    print(f"      Plan: {careplan_id}")
    print("      Command: 'quit', 'exit', '/status', '/plan'")
    print("="*40)

    # Check for Care Plan
    if not agent.care_plan:
        print(f"[Warn] No Care Plan found for ID '{careplan_id}'.")
        print("Please ask the doctor to run with --init --careplan-id=...")

    # Bootstrap Guidance
    print("\n[System] Bootstrapping session...")
    guidance = agent.bootstrap_guidance()
    
    print("-" * 40)
    print(f"Stage: {guidance.get('stage', 'Unknown')}")
    print("-" * 40)
    print(f"AI: {guidance.get('first_message_to_user', 'Hello.')}")
    
    templates = guidance.get("answer_templates", [])
    if templates:
        print("\nSuggested Replies:")
        for t in templates:
            print(f" - {t}")
    print("-" * 40)

    # Prepare test input queue if needed
    test_input_queue = []
    if args.test_input:
        test_input_queue = [args.test_input, "exit"]

    while True:
        try:
            if test_input_queue:
                user_input = test_input_queue.pop(0)
                print(f"\n[Patient] (Test): {user_input}")
            else:
                user_input = input("\n[Patient]: ").strip()
            
            if user_input.lower() in ["quit", "exit", "q"]:
                break
            
            if not user_input:
                continue

            reply = agent.chat(user_input)
            print(f"\n[CareAgent]: {reply}")
        
        except KeyboardInterrupt:
            break
        except Exception as e:
            print(f"Error: {e}")
            break

    print("\n[System] Session Ending...")
    agent.daily_summary_job()
    print("[System] Goodbye.")

if __name__ == "__main__":
    main()
