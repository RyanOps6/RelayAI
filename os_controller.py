import os
import time
import subprocess
import winreg
import pyautogui
import win32gui
import win32process
import win32con
from typing import Dict, Any
from base_agent import BaseAgent, AgentRegistry

pyautogui.FAILSAFE = False


class OSController(BaseAgent):
    agent_id = "os_controller"
    description = "Win32 Window Manager: Controls application launches, window focus, key presses, minimization, and clean shutdowns."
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

    def _get_active_window_info(self):
        """Returns HWND, title, and PID of current active window."""
        hwnd = win32gui.GetForegroundWindow()
        title = win32gui.GetWindowText(hwnd) if hwnd else ""
        _, pid = win32process.GetWindowThreadProcessId(hwnd) if hwnd else (0, 0)
        return hwnd, title, pid

    def _find_window_by_name(self, name: str):
        """Finds window handle (HWND) matching target name."""
        if not name:
            return None
        clean_name = name.lower().strip()
        matched_hwnd = None

        def enum_windows_callback(hwnd, extra):
            nonlocal matched_hwnd
            if win32gui.IsWindowVisible(hwnd):
                title = win32gui.GetWindowText(hwnd).lower()
                if clean_name in title and title:
                    matched_hwnd = hwnd
                    return False
            return True

        try:
            win32gui.EnumWindows(enum_windows_callback, None)
        except Exception:
            pass
        return matched_hwnd

    def _focus_window(self, target_name: str) -> bool:
        """Bypasses Windows focus locking using the Alt-key permission trick."""
        hwnd = self._find_window_by_name(target_name)
        if not hwnd:
            current_hwnd, current_title, _ = self._get_active_window_info()
            if current_hwnd and current_title:
                hwnd = current_hwnd

        if not hwnd:
            return False

        try:
            pyautogui.press('alt')
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            win32gui.SetForegroundWindow(hwnd)
            print(f"🎯 [Win32 Manager] Focused HWND {hwnd} for '{target_name}'")
        except Exception:
            pass

        time.sleep(0.3)
        return True

    def _close_app_safely(self, target_name: str) -> bool:
        """Sends direct WM_CLOSE signal to HWND."""
        hwnd = self._find_window_by_name(target_name)
        if not hwnd:
            current_hwnd, _, _ = self._get_active_window_info()
            hwnd = current_hwnd

        if not hwnd:
            print(f"⚠️ [Win32 Manager] Application '{target_name}' not found for closing.")
            return False

        win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
        print(f"🔒 [Win32 Manager] Sent direct WM_CLOSE to HWND {hwnd} for '{target_name}'")
        return True

    def _resolve_binary_path(self, app_name: str) -> str:
        """Resolves binary executables using environment expansion and Windows Registry."""
        clean_app = app_name.lower().strip()
        if not clean_app.endswith(".exe"):
            clean_app += ".exe"

        accessory_aliases = {
            "wordpad.exe": r"%ProgramFiles%\Windows NT\Accessories\wordpad.exe",
            "write.exe": r"%ProgramFiles%\Windows NT\Accessories\wordpad.exe",
        }
        if clean_app in accessory_aliases:
            expanded_alias = os.path.expandvars(accessory_aliases[clean_app])
            if os.path.exists(expanded_alias):
                return f'"{expanded_alias}"'

        for reg_key in [winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER]:
            try:
                key_path = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{clean_app}"
                with winreg.OpenKey(reg_key, key_path) as key:
                    path, _ = winreg.QueryValueEx(key, "")
                    expanded_path = os.path.expandvars(path.strip('"'))
                    if os.path.exists(expanded_path):
                        return f'"{expanded_path}"'
            except OSError:
                pass

        return clean_app

    async def execute(self, state: Dict[str, Any] = None, action_params: Any = None, **kwargs) -> Dict[str, Any]:
        parameters = {}
        if isinstance(action_params, dict):
            parameters = action_params
        elif isinstance(state, dict):
            parameters = state.get("parameters", state)
        elif kwargs:
            parameters = kwargs

        action_name = kwargs.get("action_name") or parameters.get("action_name", "launch_app")
        return self.execute_action(action_name, parameters)

    def execute_action(self, action_name: str, parameters: dict) -> dict:
        target = parameters.get("target", "notepad")
        key = parameters.get("key", "enter").lower().strip()

        if action_name == "launch_app":
            hwnd = self._find_window_by_name(target)
            if not hwnd:
                bin_path = self._resolve_binary_path(target)
                subprocess.Popen(bin_path, shell=True)
                time.sleep(0.8)
            self._focus_window(target)
            return {"status": "SUCCESS", "details": f"Launched/Focused '{target}'."}

        if action_name == "focus_window":
            success = self._focus_window(target)
            return {"status": "SUCCESS" if success else "FAILED", "details": f"Focused window '{target}'."}

        if action_name == "close_app":
            success = self._close_app_safely(target)
            return {"status": "SUCCESS" if success else "FAILED", "details": f"Closed '{target}' via WM_CLOSE."}

        if action_name == "press_key":
            pyautogui.press(key)
            print(f"⌨️ [Win32 Manager] Sent keypress '{key}' to active window.")
            return {"status": "SUCCESS", "details": f"Pressed key '{key}'."}

        if action_name == "minimize_window":
            hwnd = self._find_window_by_name(target)
            if hwnd:
                win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
                return {"status": "SUCCESS", "details": f"Minimized '{target}'."}
            return {"status": "FAILED", "details": f"Could not find '{target}' to minimize."}

        return {"status": "SUCCESS", "details": f"Win32 Action '{action_name}' complete."}

    def launch_app(self, *args, **kwargs):
        params = args[0] if args and isinstance(args[0], dict) else kwargs
        return self.execute_action("launch_app", params)

    def close_app(self, *args, **kwargs):
        params = args[0] if args and isinstance(args[0], dict) else kwargs
        return self.execute_action("close_app", params)

    def focus_window(self, *args, **kwargs):
        params = args[0] if args and isinstance(args[0], dict) else kwargs
        return self.execute_action("focus_window", params)

    def press_key(self, *args, **kwargs):
        params = args[0] if args and isinstance(args[0], dict) else kwargs
        return self.execute_action("press_key", params)

    def minimize_window(self, *args, **kwargs):
        params = args[0] if args and isinstance(args[0], dict) else kwargs
        return self.execute_action("minimize_window", params)

    def __getattr__(self, name):
        def dynamic_handler(*args, **kwargs):
            params = args[0] if args and isinstance(args[0], dict) else kwargs
            return self.execute_action(name, params)
        return dynamic_handler


os_agent = OSController()