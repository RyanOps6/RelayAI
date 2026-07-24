import os
import json
import asyncio
import httpx
from dotenv import load_dotenv
from openai import AsyncOpenAI
from schemas import ExecutionPlan

load_dotenv()


class Planner:
    def __init__(self):
        self.nvidia_key = os.getenv("NVIDIA_API_KEY_P") or os.getenv("NVIDIA_API_KEY")
        self.client = AsyncOpenAI(
            base_url="https://integrate.api.nvidia.com/v1",
            api_key=self.nvidia_key,
            timeout=httpx.Timeout(8.0, connect=3.0)
        )

        original_create = self.client.chat.completions.create

        async def patched_create(*args, **kwargs):
            kwargs.pop("parallel_tool_calls", None)
            return await original_create(*args, **kwargs)

        self.client.chat.completions.create = patched_create

    async def generate_plan(self, user_goal: str) -> ExecutionPlan:
        """Parses natural phrasing into structured, multi-worker execution plans."""
        tools = [
            {
                "type": "function",
                "function": {
                    "name": "dispatch_os_plan",
                    "description": "Dispatches sequential actions to specialized worker agents (os_controller, uia_controller, cli_controller).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "actions": {
                                "type": "array",
                                "description": "Ordered list of steps to fulfill user request.",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "agent_id": {
                                            "type": "string",
                                            "enum": ["os_controller", "uia_controller", "cli_controller"],
                                            "description": "Worker agent responsible for this step."
                                        },
                                        "action_name": {
                                            "type": "string",
                                            "description": "Specific action name (e.g. launch_app, focus_window, close_app, press_key, click_button, handle_save_prompt, set_text, run_cmd)."
                                        },
                                        "target": {"type": "string", "description": "Target window/app name."},
                                        "text": {"type": "string", "description": "Text payload or filename if applicable."},
                                        "button_name": {"type": "string", "description": "Button title for UIA clicks (e.g. 'Save', 'Don't save', 'Cancel')."},
                                        "key": {"type": "string", "description": "Key string for keypresses (e.g. 'enter', 'escape', 'tab')."},
                                        "mode": {"type": "string", "description": "Save prompt mode ('dont_save', 'save', 'cancel')."},
                                        "command": {"type": "string", "description": "PowerShell command string."}
                                    },
                                    "required": ["agent_id", "action_name"]
                                }
                            }
                        },
                        "required": ["actions"]
                    }
                }
            }
        ]

        try:
            print("🧠 [Planner] Routing intent across Multi-Worker agents...")
            response = await asyncio.wait_for(
                self.client.chat.completions.create(
                    model="meta/llama-3.1-8b-instruct",
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "You are a Windows Multi-Agent Router. Decompose the request into sequential steps assigned to the best agent:\n\n"
                                "WORKER ROUTING RULES:\n"
                                "1. Window/App Lifecycle (launch, focus, close, minimize) & Raw Keypresses (enter, escape) -> agent_id: 'os_controller'\n"
                                "2. UI Button Clicks, Setting Text, Save As Pop-ups, Dialogs -> agent_id: 'uia_controller'\n"
                                "3. Background File Operations, Killing Processes, PowerShell -> agent_id: 'cli_controller'\n\n"
                                "MAPPING EXAMPLES:\n"
                                "- 'click enter' or 'press enter' -> os_controller, action_name: 'press_key', key: 'enter'\n"
                                "- 'click cancel' or 'cancel pop up' -> uia_controller, action_name: 'click_button', button_name: 'Cancel'\n"
                                "- 'click save' or 'click save button' -> uia_controller, action_name: 'click_button', button_name: 'Save'\n"
                                "- 'write hello.txt in file name' -> uia_controller, action_name: 'set_text', text: 'hello.txt'\n"
                                "- 'close notepad' -> os_controller, action_name: 'close_app', target: 'notepad'"
                            )
                        },
                        {"role": "user", "content": user_goal}
                    ],
                    tools=tools,
                    tool_choice={"type": "function", "function": {"name": "dispatch_os_plan"}},
                    temperature=0.1
                ),
                timeout=4.0
            )

            tool_call = response.choices[0].message.tool_calls[0]
            args = json.loads(tool_call.function.arguments)
            raw_actions = args.get("actions", [])

            steps = []
            for idx, act in enumerate(raw_actions, start=1):
                agent_id = act.get("agent_id", "os_controller")
                action_name = act.get("action_name", "launch_app")

                steps.append({
                    "step_id": f"step_{idx}",
                    "step_number": idx,
                    "agent_id": agent_id,
                    "action_name": action_name,
                    "description": f"Step {idx}: [{agent_id}] -> {action_name}",
                    "parameters": {
                        "target": act.get("target", "notepad"),
                        "text": act.get("text", ""),
                        "button_name": act.get("button_name", "Save"),
                        "key": act.get("key", "enter"),
                        "mode": act.get("mode", "dont_save"),
                        "command": act.get("command", "")
                    }
                })

            if not steps:
                steps = [{
                    "step_id": "step_1",
                    "step_number": 1,
                    "agent_id": "os_controller",
                    "action_name": "launch_app",
                    "description": f"Execute '{user_goal}'",
                    "parameters": {"target": "notepad"}
                }]

            return ExecutionPlan(
                goal=user_goal,
                steps=steps,
                total_steps=len(steps)
            )

        except Exception as err:
            print(f"⚠️ [Planner Fallback Triggered] {err}")
            return ExecutionPlan(
                goal=user_goal,
                steps=[
                    {
                        "step_id": "step_1",
                        "step_number": 1,
                        "agent_id": "os_controller",
                        "action_name": "launch_app",
                        "description": f"Fallback execution for '{user_goal}'",
                        "parameters": {"target": "notepad"}
                    }
                ],
                total_steps=1
            )