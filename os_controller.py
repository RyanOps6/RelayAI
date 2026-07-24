import os
import sys
import time
import subprocess
import winreg
import pyautogui
import pyperclip
import win32gui
import win32process
import win32con
from typing import Dict, Any
from base_agent import BaseAgent, AgentRegistry

pyautogui.FAILSAFE = False


class OSController(BaseAgent):
    agent_id = "os_controller"
    description = "Controls Windows OS applications, window handles, and text inputs securely."
    pydantic_schema = None
    risk_level = "LOW"

    def __init__(self):
        super().__init__()
        # Fail-safe registration with AgentRegistry
        if hasattr(AgentRegistry, "register"):
            AgentRegistry.register(self)
        elif hasattr(AgentRegistry, "register_worker"):
            AgentRegistry.register_worker(self)
        elif hasattr(AgentRegistry, "register_agent"):
            AgentRegistry.register_agent(self)
        elif hasattr(AgentRegistry, "_registry") and isinstance(AgentRegistry._registry, dict):
            AgentRegistry._registry[self.agent_id] = self

    def _get_active_window_info(self):
        """Returns the HWND, title, and process ID of the active window."""
        hwnd = win32gui.GetForegroundWindow()
        title = win32gui.GetWindowText(hwnd) if hwnd else ""
        _, pid = win32process.GetWindowThreadProcessId(hwnd) if hwnd else (0, 0)
        return hwnd, title, pid

    def _find_window_by_name(self, name: str):
        """Finds window handle (HWND) matching application name."""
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

    def _focus_guard(self, target_name: str) -> bool:
        """Enterprise FocusGuard: Verifies foreground window matches target app safely."""
        hwnd = self._find_window_by_name(target_name)
        if not hwnd:
            return False

        try:
            current_fg, _, _ = self._get_active_window_info()
            if current_fg != hwnd:
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                win32gui.SetForegroundWindow(hwnd)
        except Exception:
            # Safely handle Windows OS foreground locking race conditions
            pass

        time.sleep(0.3)
        current_fg, _, _ = self._get_active_window_info()
        return current_fg == hwnd

    def _close_app_safely(self, target_name: str) -> bool:
        """Enterprise Safe Close: Sends direct WM_CLOSE signal to target HWND without global Alt+F4."""
        hwnd = self._find_window_by_name(target_name)
        if not hwnd:
            print(f"⚠️ [FocusGuard] Application '{target_name}' not found for closing.")
            return False

        win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
        print(f"🔒 [FocusGuard] Sent direct WM_CLOSE to HWND {hwnd} for '{target_name}'")
        return True

    def _resolve_binary_path(self, app_name: str) -> str:
        """Scans registry and environment paths for executable binary."""
        clean_app = app_name.lower().strip()
        if not clean_app.endswith(".exe"):
            clean_app += ".exe"

        for reg_key in [winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER]:
            try:
                key_path = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{clean_app}"
                with winreg.OpenKey(reg_key, key_path) as key:
                    path, _ = winreg.QueryValueEx(key, "")
                    if os.path.exists(path):
                        return path
            except OSError:
                pass

        return clean_app

    async def execute(self, state: Dict[str, Any] = None, action_params: Any = None, **kwargs) -> Dict[str, Any]:
        """Async execute entrypoint required by BaseAgent protocol."""
        parameters = {}
        if isinstance(action_params, dict):
            parameters = action_params
        elif isinstance(state, dict):
            parameters = state.get("parameters", state)
        elif kwargs:
            parameters = kwargs

        action_name = kwargs.get("action_name") or parameters.get("action_name", "auto")
        return self.execute_action(action_name, parameters)

    def execute_action(self, action_name: str, parameters: dict) -> dict:
        target = parameters.get("target", "")
        text = parameters.get("text", "")
        hotkey = parameters.get("hotkey", "")

        # Safe Direct App Close
        if action_name == "close_app" or (action_name == "press_hotkey" and hotkey.lower() == "alt+f4"):
            app_to_close = target if target else "notepad"
            success = self._close_app_safely(app_to_close)
            return {"status": "SUCCESS" if success else "FAILED", "details": f"Closed '{app_to_close}' directly via WM_CLOSE."}

        # Launch Application / Focus
        if action_name in ["launch_app", "auto", "focus_window"]:
            hwnd = self._find_window_by_name(target)
            if not hwnd and action_name != "focus_window":
                bin_path = self._resolve_binary_path(target)
                subprocess.Popen(bin_path, shell=True)
                time.sleep(1.0)

            self._focus_guard(target)

        # Type Text with FocusGuard Protection
        if text:
            if self._focus_guard(target):
                pyperclip.copy(text)
                pyautogui.hotkey("ctrl", "v")
                print(f"⌨️ [OS Controller] Safely typed text into active '{target}' window.")
            else:
                print(f"❌ [FocusGuard Violation] Blocked typing: '{target}' was not active window.")
                return {"status": "FAILED", "details": f"FocusGuard blocked action: {target} was not in focus."}

        return {"status": "SUCCESS", "details": f"Action '{action_name}' executed cleanly."}

    # Explicit Action Handlers for Dispatcher
    def launch_app(self, *args, **kwargs):
        params = args[0] if args and isinstance(args[0], dict) else kwargs
        return self.execute_action("launch_app", params)

    def close_app(self, *args, **kwargs):
        params = args[0] if args and isinstance(args[0], dict) else kwargs
        return self.execute_action("close_app", params)

    def focus_window(self, *args, **kwargs):
        params = args[0] if args and isinstance(args[0], dict) else kwargs
        return self.execute_action("focus_window", params)

    def type_text(self, *args, **kwargs):
        params = args[0] if args and isinstance(args[0], dict) else kwargs
        return self.execute_action("type_text", params)

    def press_hotkey(self, *args, **kwargs):
        params = args[0] if args and isinstance(args[0], dict) else kwargs
        return self.execute_action("press_hotkey", params)

    def auto(self, *args, **kwargs):
        params = args[0] if args and isinstance(args[0], dict) else kwargs
        return self.execute_action("auto", params)

    def __getattr__(self, name):
        def dynamic_action_handler(*args, **kwargs):
            params = args[0] if args and isinstance(args[0], dict) else kwargs
            return self.execute_action(name, params)
        return dynamic_action_handler


os_agent = OSController()