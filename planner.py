import os
import re
import json
import httpx
from dotenv import load_dotenv
from openai import AsyncOpenAI
from schemas import ExecutionPlan
from base_agent import AgentRegistry

load_dotenv()

class Planner:
    def __init__(self):
        self.nvidia_key = os.getenv("NVIDIA_API_KEY_P") or os.getenv("NVIDIA_API_KEY")
        self.client = AsyncOpenAI(
            base_url="https://integrate.api.nvidia.com/v1",
            api_key=self.nvidia_key,
            timeout=httpx.Timeout(60.0, connect=10.0)
        )

        original_create = self.client.chat.completions.create
        async def patched_create(*args, **kwargs):
            kwargs.pop("parallel_tool_calls", None)
            kwargs.pop("response_format", None)
            return await original_create(*args, **kwargs)
        self.client.chat.completions.create = patched_create

    async def generate_plan(self, user_goal: str) -> ExecutionPlan:
        tools_info = AgentRegistry.list_agents_info()
        
        system_prompt = (
            "You are an expert AI Windows Task Orchestrator. Decompose the user's goal into minimal, precise, executable steps.\n\n"
            f"Available Workers & Tools:\n{tools_info}\n\n"
            "SMART ACTION SPECIFICATION FOR 'os_controller':\n"
            "- Pass composite instructions cleanly!\n"
            "  e.g., Launch & type -> action_name: 'auto', parameters: {'target': 'notepad', 'text': 'hello world'}\n"
            "- 'launch_app': parameters -> {'target': 'app_name'}\n"
            "- 'close_app': parameters -> {'target': 'app_name'}\n"
            "- 'type_text': parameters -> {'text': 'text to type', 'target': 'app_name'}\n\n"
            "CRITICAL REQUIREMENT:\n"
            "Reply ONLY with a raw JSON object matching the exact schema below without markdown code blocks:\n"
            "{\n"
            "  \"goal\": \"string\",\n"
            "  \"steps\": [\n"
            "    {\n"
            "      \"step_id\": \"step_1\",\n"
            "      \"step_number\": 1,\n"
            "      \"agent_id\": \"os_controller\",\n"
            "      \"action_name\": \"auto\",\n"
            "      \"description\": \"Open Notepad and write hello world\",\n"
            "      \"parameters\": {\"target\": \"notepad\", \"text\": \"hello world\"}\n"
            "    }\n"
            "  ],\n"
            "  \"total_steps\": 1\n"
            "}"
        )

        response = await self.client.chat.completions.create(
            model="mistralai/mistral-nemotron",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"User Goal: '{user_goal}'"}
            ],
            temperature=0.1
        )

        raw_content = response.choices[0].message.content or "{}"
        
        json_match = re.search(r"\{.*\}", raw_content, re.DOTALL)
        if json_match:
            raw_content = json_match.group(0)

        plan_dict = json.loads(raw_content)
        return ExecutionPlan(**plan_dict)