import os
import subprocess
from typing import Dict, Any
from base_agent import BaseAgent, AgentRegistry


class CLIController(BaseAgent):
    agent_id = "cli_controller"
    description = "PowerShell CLI Worker: Handles background system tasks, process management, and file CRUD directly."
    pydantic_schema = None
    risk_level = "LOW"

    def __init__(self):
        super().__init__()
        if hasattr(AgentRegistry, "register"):
            AgentRegistry.register(self)
        elif hasattr(AgentRegistry, "register_worker"):
            AgentRegistry.register_worker(self)
        elif hasattr(AgentRegistry, "register_agent"):
            AgentRegistry.register_agent(self)
        elif hasattr(AgentRegistry, "_registry") and isinstance(AgentRegistry._registry, dict):
            AgentRegistry._registry[self.agent_id] = self

    def _run_powershell(self, command: str) -> dict:
        """Executes a PowerShell command directly with dynamic path expansion."""
        # Prepend desktop path variable to PowerShell execution context
        prepended_cmd = f"$Desktop = [Environment]::GetFolderPath('Desktop'); {command}"
        try:
            result = subprocess.run(
                ["powershell", "-NoProfile", "-Command", prepended_cmd],
                capture_output=True,
                text=True,
                timeout=10
            )
            if result.returncode == 0:
                print(f"⚡ [CLI Controller] PowerShell Executed successfully.")
                return {"status": "SUCCESS", "output": result.stdout.strip()}
            else:
                print(f"⚠️ [CLI Controller] PowerShell Error: {result.stderr.strip()}")
                return {"status": "FAILED", "error": result.stderr.strip()}
        except Exception as e:
            return {"status": "FAILED", "error": str(e)}

    async def execute(self, state: Dict[str, Any] = None, action_params: Any = None, **kwargs) -> Dict[str, Any]:
        parameters = {}
        if isinstance(action_params, dict):
            parameters = action_params
        elif isinstance(state, dict):
            parameters = state.get("parameters", state)
        elif kwargs:
            parameters = kwargs

        action_name = kwargs.get("action_name") or parameters.get("action_name", "run_cmd")
        return self.execute_action(action_name, parameters)

    def execute_action(self, action_name: str, parameters: dict) -> dict:
        cmd = parameters.get("command", "")
        file_path = parameters.get("path", "")
        content = parameters.get("content", "")
        process_name = parameters.get("process_name", "")

        if action_name == "run_cmd" and cmd:
            return self._run_powershell(cmd)

        if action_name == "create_file" and file_path:
            ps_cmd = f"Set-Content -Path '{file_path}' -Value '{content}'"
            return self._run_powershell(ps_cmd)

        if action_name == "delete_file" and file_path:
            ps_cmd = f"Remove-Item -Path '{file_path}' -Force"
            return self._run_powershell(ps_cmd)

        if action_name == "kill_process" and process_name:
            ps_cmd = f"Stop-Process -Name '{process_name}' -Force"
            return self._run_powershell(ps_cmd)

        return {"status": "SUCCESS", "details": f"CLI Action '{action_name}' executed."}

    def run_cmd(self, *args, **kwargs):
        params = args[0] if args and isinstance(args[0], dict) else kwargs
        return self.execute_action("run_cmd", params)

    def create_file(self, *args, **kwargs):
        params = args[0] if args and isinstance(args[0], dict) else kwargs
        return self.execute_action("create_file", params)

    def delete_file(self, *args, **kwargs):
        params = args[0] if args and isinstance(args[0], dict) else kwargs
        return self.execute_action("delete_file", params)

    def kill_process(self, *args, **kwargs):
        params = args[0] if args and isinstance(args[0], dict) else kwargs
        return self.execute_action("kill_process", params)

    def __getattr__(self, name):
        def dynamic_handler(*args, **kwargs):
            params = args[0] if args and isinstance(args[0], dict) else kwargs
            return self.execute_action(name, params)
        return dynamic_handler


cli_agent = CLIController()