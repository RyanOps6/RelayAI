import asyncio
import json
import os
import re
from dotenv import load_dotenv
import httpx
from openai import AsyncOpenAI
from schemas import ExecutionPlan

load_dotenv()


class Planner:

  def __init__(self):
    self.nvidia_key = os.getenv('NVIDIA_API_KEY_P') or os.getenv(
        'NVIDIA_API_KEY'
    )
    self.client = AsyncOpenAI(
        base_url='https://integrate.api.nvidia.com/v1',
        api_key=self.nvidia_key,
        timeout=httpx.Timeout(8.0, connect=3.0),
    )

    # Patch client to strip parameters unsupported by NVIDIA NIM
    original_create = self.client.chat.completions.create

    async def patched_create(*args, **kwargs):
      kwargs.pop('parallel_tool_calls', None)
      return await original_create(*args, **kwargs)

    self.client.chat.completions.create = patched_create

  async def generate_plan(self, user_goal: str) -> ExecutionPlan:
    """Parses natural phrasing into structured execution plans using native tool calling."""
    tools = [{
        'type': 'function',
        'function': {
            'name': 'dispatch_os_action',
            'description': (
                'Dispatches a target OS action to the os_controller worker.'
            ),
            'parameters': {
                'type': 'object',
                'properties': {
                    'action_name': {
                        'type': 'string',
                        'enum': [
                            'auto',
                            'launch_app',
                            'close_app',
                            'focus_window',
                            'type_text',
                            'press_hotkey',
                        ],
                    },
                    'target': {
                        'type': 'string',
                        'description': (
                            'Target application name (e.g. notepad, chrome).'
                        ),
                    },
                    'text': {
                        'type': 'string',
                        'description': (
                            'Text content to write or type, if applicable.'
                        ),
                    },
                    'hotkey': {
                        'type': 'string',
                        'description': (
                            'Keyboard key combination, if applicable.'
                        ),
                    },
                },
                'required': ['action_name', 'target'],
            },
        },
    }]

    try:
      print('🧠 [Planner] Parsing intent via Native Tool Calling...')
      response = await asyncio.wait_for(
          self.client.chat.completions.create(
              model='meta/llama-3.1-8b-instruct',
              messages=[{
                  'role': 'system',
                  'content': (
                      "You are a Windows OS Planner. Map user goal to"
                      " 'dispatch_os_action'."
                  ),
              }, {'role': 'user', 'content': user_goal}],
              tools=tools,
              tool_choice={
                  'type': 'function',
                  'function': {'name': 'dispatch_os_action'},
              },
              temperature=0.1,
          ),
          timeout=4.0,
      )

      tool_call = response.choices[0].message.tool_calls[0]
      args = json.loads(tool_call.function.arguments)

      return ExecutionPlan(
          goal=user_goal,
          steps=[{
              'step_id': 'step_1',
              'step_number': 1,
              'agent_id': 'os_controller',
              'action_name': args.get('action_name', 'auto'),
              'description': (
                  f"Execute '{args.get('action_name')}' for"
                  f" '{args.get('target')}'"
              ),
              'parameters': {
                  'target': args.get('target', 'notepad'),
                  'text': args.get('text', ''),
                  'hotkey': args.get('hotkey', ''),
              },
          }],
          total_steps=1,
      )

    except Exception as err:
      print(f'⚠️ [Planner Fallback Triggered] {err}')
      # Resilient fallback plan for direct tasks
      return ExecutionPlan(
          goal=user_goal,
          steps=[{
              'step_id': 'step_1',
              'step_number': 1,
              'agent_id': 'os_controller',
              'action_name': 'auto',
              'description': f"Fallback execution for '{user_goal}'",
              'parameters': {'target': 'notepad', 'text': user_goal},
          }],
          total_steps=1,
      )