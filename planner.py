import os
import re
import json
import asyncio
import httpx
from dotenv import load_dotenv
from openai import AsyncOpenAI
from schemas import ExecutionPlan
from base_agent import AgentRegistry
from redis_task_ledger import TaskLedger

load_dotenv()

class Planner:
    def __init__(self):
        self.nvidia_key = os.getenv("NVIDIA_API_KEY_P") or os.getenv("NVIDIA_API_KEY")
        self.client = AsyncOpenAI(
            base_url="https://integrate.api.nvidia.com/v1",
            api_key=self.nvidia_key,
            timeout=httpx.Timeout(10.0, connect=3.0)
        )
        self.ledger = TaskLedger()

        # Patch client to strip parameters unsupported by NVIDIA NIM
        original_create = self.client.chat.completions.create
        async def patched_create(*args, **kwargs):
            kwargs.pop("parallel_tool_calls", None)
            kwargs.pop("response_format", None)
            return await original_create(*args, **kwargs)
        self.client.chat.completions.create = patched_create

    async def _get_live_desktop_state(self) -> str:
        """Fetches active desktop telemetry from Redis."""
        try:
            telemetry_raw = await self.ledger.redis.get("os:telemetry")
            if telemetry_raw:
                telemetry = json.loads(telemetry_raw)
                windows = telemetry.get("open_windows", [])
                active_win = telemetry.get("active_window", {}).get("title", "None")
                open_titles = [w.get("title", "") for w in windows if w.get("title")]
                return f"Active Window: '{active_win}'. Open Windows: {open_titles}"
        except Exception:
            pass
        return "Desktop state clean or unavailable."

    def _try_fast_path(self, goal: str) -> ExecutionPlan | None:
        """Fast-Path Bypass: Intercepts single or compound direct OS commands locally in 0ms."""
        clean_goal = goal.lower().strip()

        # Reject complex multi-turn logic containing sequential conjunctions
        if any(keyword in clean_goal for keyword in [" and then ", " after that ", " search ", " find "]):
            return None

        # 1. Open + Type Compound Pattern (e.g. "open notepad and write hello world")
        open_type_match = re.match(r"^(?:open|launch|start|run)\s+([a-zA-Z0-9_-]+)\s+and\s+(?:type|write|input|put)\s+(.+)$", clean_goal)
        if open_type_match:
            app_target = open_type_match.group(1).strip()
            text_content = open_type_match.group(2).strip().strip('"\'')
            print(f"⚡ [Planner Fast-Path] Local 0ms plan created for launching '{app_target}' and typing '{text_content}'")
            return ExecutionPlan(
                goal=goal,
                steps=[
                    {
                        "step_id": "step_1",
                        "step_number": 1,
                        "agent_id": "os_controller",
                        "action_name": "auto",
                        "description": f"Open {app_target} and write text",
                        "parameters": {"target": app_target, "text": text_content}
                    }
                ],
                total_steps=1
            )

        # 2. Type/Write Pattern (e.g. "type hello in notepad", "write test in word")
        type_match = re.match(r"^(?:type|write|input|put)\s+(.+?)(?:\s+(?:in|into|on)\s+([a-zA-Z0-9_-]+))?$", clean_goal)
        if type_match:
            text_content = type_match.group(1).strip().strip('"\'')
            app_target = type_match.group(2).strip() if type_match.group(2) else "notepad"
            print(f"⚡ [Planner Fast-Path] Local 0ms plan created for typing '{text_content}' in '{app_target}'")
            return ExecutionPlan(
                goal=goal,
                steps=[
                    {
                        "step_id": "step_1",
                        "step_number": 1,
                        "agent_id": "os_controller",
                        "action_name": "auto",
                        "description": f"Type '{text_content}' into '{app_target}'",
                        "parameters": {"target": app_target, "text": text_content}
                    }
                ],
                total_steps=1
            )

        # 3. Open/Launch Pattern (e.g. "open notepad", "launch chrome")
        open_match = re.match(r"^(?:open|launch|start|run)\s+([a-zA-Z0-9_-]+)$", clean_goal)
        if open_match:
            app_target = open_match.group(1).strip()
            print(f"⚡ [Planner Fast-Path] Local 0ms plan created for launching '{app_target}'")
            return ExecutionPlan(
                goal=goal,
                steps=[
                    {
                        "step_id": "step_1",
                        "step_number": 1,
                        "agent_id": "os_controller",
                        "action_name": "launch_app",
                        "description": f"Launch application '{app_target}'",
                        "parameters": {"target": app_target}
                    }
                ],
                total_steps=1
            )

        # 4. Close/Kill Pattern (e.g. "close notepad", "kill chrome")
        close_match = re.match(r"^(?:close|kill|terminate|exit|stop)\s+([a-zA-Z0-9_-]+)$", clean_goal)
        if close_match:
            app_target = close_match.group(1).strip()
            print(f"⚡ [Planner Fast-Path] Local 0ms plan created for closing '{app_target}'")
            return ExecutionPlan(
                goal=goal,
                steps=[
                    {
                        "step_id": "step_1",
                        "step_number": 1,
                        "agent_id": "os_controller",
                        "action_name": "close_app",
                        "description": f"Close application '{app_target}'",
                        "parameters": {"target": app_target}
                    }
                ],
                total_steps=1
            )

        # 5. Focus/Switch Pattern (e.g. "focus notepad", "switch to chrome")
        focus_match = re.match(r"^(?:focus|switch to|show)\s+([a-zA-Z0-9_-]+)$", clean_goal)
        if focus_match:
            app_target = focus_match.group(1).strip()
            print(f"⚡ [Planner Fast-Path] Local 0ms plan created for focusing '{app_target}'")
            return ExecutionPlan(
                goal=goal,
                steps=[
                    {
                        "step_id": "step_1",
                        "step_number": 1,
                        "agent_id": "os_controller",
                        "action_name": "focus_window",
                        "description": f"Focus window for '{app_target}'",
                        "parameters": {"target": app_target}
                    }
                ],
                total_steps=1
            )

        return None

    async def _call_llm_model(self, model_id: str, system_prompt: str, user_goal: str) -> str:
        """Sends chat completion request to NVIDIA NIM."""
        response = await self.client.chat.completions.create(
            model=model_id,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"User Goal: '{user_goal}'"}
            ],
            temperature=0.1
        )
        return response.choices[0].message.content or "{}"

    async def generate_plan(self, user_goal: str) -> ExecutionPlan:
        # Step 1: Check Fast-Path (0ms local execution)
        fast_plan = self._try_fast_path(user_goal)
        if fast_plan:
            return fast_plan

        # Step 2: Build Prompt for Complex Goals
        tools_info = AgentRegistry.list_agents_info()
        desktop_state = await self._get_live_desktop_state()
        
        system_prompt = (
            "You are an expert AI Windows Task Orchestrator. Decompose the user's goal into minimal, precise, executable steps.\n\n"
            f"CURRENT DESKTOP STATE:\n{desktop_state}\n\n"
            f"Available Workers & Tools:\n{tools_info}\n\n"
            "ACTIONS SPECIFICATION FOR 'os_controller':\n"
            "- 'auto': parameters -> {'target': 'app_name', 'text': 'text_to_type'}\n"
            "- 'launch_app': parameters -> {'target': 'app_name'}\n"
            "- 'close_app': parameters -> {'target': 'app_name'}\n"
            "- 'focus_window': parameters -> {'target': 'app_name'}\n"
            "- 'type_text': parameters -> {'text': 'text to type', 'target': 'app_name'}\n"
            "- 'press_hotkey': parameters -> {'hotkey': 'key_combination'}\n\n"
            "CRITICAL INSTRUCTION:\n"
            "Reply ONLY with a raw JSON object matching the exact schema below without markdown formatting:\n"
            "{\n"
            "  \"goal\": \"string\",\n"
            "  \"steps\": [\n"
            "    {\n"
            "      \"step_id\": \"step_1\",\n"
            "      \"step_number\": 1,\n"
            "      \"agent_id\": \"os_controller\",\n"
            "      \"action_name\": \"auto\",\n"
            "      \"description\": \"Open Notepad and write text\",\n"
            "      \"parameters\": {\"target\": \"notepad\", \"text\": \"hello world\"}\n"
            "    }\n"
            "  ],\n"
            "  \"total_steps\": 1\n"
            "}"
        )

        primary_model = "meta/llama-3.1-70b-instruct"
        fallback_model = "meta/llama-3.1-8b-instruct"
        raw_content = ""

        # Step 3: Attempt Primary Model
        try:
            print(f"🧠 [Planner] Planning complex goal via primary model '{primary_model}'...")
            raw_content = await asyncio.wait_for(
                self._call_llm_model(primary_model, system_prompt, user_goal),
                timeout=5.0
            )
        except Exception as err:
            print(f"⚠️ [Planner] Primary model '{primary_model}' failed or timed out ({err}). Switching to fallback '{fallback_model}'...")
            
            # Step 4: Attempt Fallback Model
            try:
                raw_content = await asyncio.wait_for(
                    self._call_llm_model(fallback_model, system_prompt, user_goal),
                    timeout=5.0
                )
            except Exception as fallback_err:
                raise RuntimeError(f"Both primary and fallback models failed: {fallback_err}")

        # Step 5: Extract JSON via Regex
        json_match = re.search(r"\{.*\}", raw_content, re.DOTALL)
        if json_match:
            raw_content = json_match.group(0)

        plan_dict = json.loads(raw_content)
        return ExecutionPlan(**plan_dict)