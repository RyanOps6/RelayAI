import os
import subprocess
import asyncio
import json
import winreg
import win32gui
import win32con
import pyautogui
import pyperclip
from typing import Dict, Any, Optional
from pydantic import BaseModel, Field, model_validator
from base_agent import BaseAgent, AgentRegistry
from redis_task_ledger import TaskLedger

pyautogui.FAILSAFE = False

class OSControllerParams(BaseModel):
    action_name: str = Field(default="auto", description="Action: 'auto', 'launch_app', 'close_app', 'focus_window', 'check_status', 'type_text', 'press_hotkey'")
    target: Optional[str] = Field(default=None, description="App name or window title (e.g. 'notepad', 'vlc', 'chrome')")
    text: Optional[str] = Field(default=None, description="Text string to type into active window")
    hotkey: Optional[str] = Field(default=None, description="Keyboard shortcut (e.g., 'alt+f4', 'ctrl+s', 'enter')")

    @model_validator(mode='before')
    @classmethod
    def flex_params(cls, data: Any) -> Any:
        if isinstance(data, dict):
            action = data.get("action_name") or data.get("action") or "auto"
            data["action_name"] = action
            
            if not data.get("target"):
                for alt_key in ["process_name", "app_name", "name", "app", "target_name", "window_title"]:
                    if alt_key in data and data[alt_key]:
                        data["target"] = data[alt_key]
                        break
        return data

class OSControllerAgent(BaseAgent):
    agent_id = "os_controller"
    description = "Controls native Windows OS applications, window focusing, typing, hotkeys, and process management."
    pydantic_schema = OSControllerParams
    risk_level = "LOW"

    def __init__(self):
        self.ledger = TaskLedger()

    # --- Synchronous Win32 Helpers (Run off-thread via asyncio.to_thread) ---
    def _sync_find_hwnd(self, target_name: str) -> Optional[int]:
        target_lower = target_name.lower().strip() if target_name else ""
        found_hwnd = None

        def enum_windows_callback(hwnd, extra):
            nonlocal found_hwnd
            if win32gui.IsWindowVisible(hwnd):
                title = win32gui.GetWindowText(hwnd).lower()
                if target_lower in title or ("notepad" in target_lower and "notepad" in title):
                    found_hwnd = hwnd
                    return False
            return True

        try:
            win32gui.EnumWindows(enum_windows_callback, None)
        except Exception:
            pass

        return found_hwnd

    def _sync_force_focus(self, hwnd: int) -> bool:
        if not hwnd or not win32gui.IsWindow(hwnd):
            return False
        try:
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            pyautogui.press('alt')
            win32gui.SetForegroundWindow(hwnd)
            win32gui.BringWindowToTop(hwnd)
            return True
        except Exception as e:
            print(f"⚠️ [OS Controller] Focus Fallback: {e}")
            try:
                win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
                return True
            except Exception:
                return False

    def _sync_paste_text(self, hwnd: Optional[int], text: str) -> None:
        if hwnd:
            self._sync_force_focus(hwnd)
            rect = win32gui.GetWindowRect(hwnd)
            left, top, right, bottom = rect
            width = right - left
            height = bottom - top
            center_x = left + (width // 2)
            center_y = top + (height // 2) + 20
            
            print(f"🖱️ [OS Controller] Clicking center ({center_x}, {center_y}) for active caret...")
            pyautogui.click(center_x, center_y)

        pyperclip.copy(text)
        pyautogui.hotkey('ctrl', 'v')

    # --- Async Non-Blocking Methods ---
    async def _wait_for_window_ready(self, target_name: str, max_wait_sec: float = 3.0) -> Optional[int]:
        start_time = asyncio.get_event_loop().time()
        while (asyncio.get_event_loop().time() - start_time) < max_wait_sec:
            hwnd = await asyncio.to_thread(self._sync_find_hwnd, target_name)
            if hwnd:
                return hwnd
            await asyncio.sleep(0.1)
        return None

    def _resolve_binary_path(self, app_name: str) -> str:
        app = app_name.lower().strip()
        known_apps = {
            "notepad": "notepad.exe",
            "vlc": "vlc.exe",
            "chrome": "chrome.exe",
            "calc": "calc.exe",
            "cmd": "cmd.exe"
        }
        exe_name = known_apps.get(app, app)
        if not exe_name.endswith(".exe"):
            exe_name = f"{exe_name}.exe"

        for hkey in [winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER]:
            try:
                reg_path = f"SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths\\{exe_name}"
                with winreg.OpenKey(hkey, reg_path) as key:
                    path, _ = winreg.QueryValueEx(key, "")
                    if os.path.exists(path):
                        return path
            except Exception:
                pass

        return exe_name

    async def execute(self, state: Dict[str, Any], action_params: OSControllerParams) -> Dict[str, Any]:
        action = (action_params.action_name or "auto").lower().strip()
        target = action_params.target or ""
        text = action_params.text or ""
        hotkey = action_params.hotkey or ""

        print(f"⚡ [OS Controller] Action: '{action}' | Target: '{target}' | Text: '{text}' | Hotkey: '{hotkey}'")

        # Smart Compound Handler: Launch + Type in one seamless pass
        if action == "auto" or (target and text):
            return await self._handle_compound_action(target or "notepad", text)

        if action in ["launch_app", "open_app", "launch", "open", "start"]:
            return await self._launch_app(target)
        elif action in ["close_app", "close_window", "close", "kill", "terminate"]:
            return await self._close_app(target)
        elif action in ["focus_window", "switch_window", "focus"]:
            return await self._focus_window(target)
        elif action in ["type_text", "type", "write"]:
            return await self._type_text(text, target)
        elif action in ["press_hotkey", "hotkey", "shortcut"]:
            return await self._press_hotkey(hotkey)
        else:
            return await self._launch_app(target)

    async def _handle_compound_action(self, target_app: str, text: Optional[str]) -> Dict[str, Any]:
        """Smart autonomous execution pass."""
        launch_res = await self._launch_app(target_app)
        if launch_res.get("status") == "FAILED":
            return launch_res

        if text:
            await asyncio.sleep(0.2)
            type_res = await self._type_text(text, target_app)
            return type_res

        return launch_res

    async def _launch_app(self, app_name: str) -> Dict[str, Any]:
        if not app_name:
            app_name = "notepad"

        hwnd = await asyncio.to_thread(self._sync_find_hwnd, app_name)
        if hwnd:
            print(f"ℹ️ [OS Controller] '{app_name}' is ALREADY OPEN. Focusing HWND {hwnd}.")
            await asyncio.to_thread(self._sync_force_focus, hwnd)
            return {"status": "SUCCESS", "message": f"Focused existing window for '{app_name}'."}

        resolved_path = self._resolve_binary_path(app_name)
        print(f"🚀 [OS Controller] Launching binary: '{resolved_path}'")

        try:
            os.startfile(resolved_path)
        except Exception:
            try:
                subprocess.Popen([resolved_path], shell=True)
            except Exception as err:
                return {"status": "FAILED", "error": f"Failed to launch '{app_name}': {str(err)}"}

        hwnd = await self._wait_for_window_ready(app_name, max_wait_sec=3.0)
        if hwnd:
            await asyncio.to_thread(self._sync_force_focus, hwnd)
            print(f"✅ [OS Controller] Window '{app_name}' ready with HWND {hwnd}.")
            return {"status": "SUCCESS", "message": f"Successfully launched '{app_name}'."}

        return {"status": "SUCCESS", "message": f"Launched '{app_name}'."}

    async def _close_app(self, target_name: str) -> Dict[str, Any]:
        target_lower = target_name.lower().strip() if target_name else "notepad"
        proc_kill = "notepad.exe" if "notepad" in target_lower else f"{target_lower}.exe"
        
        try:
            await asyncio.to_thread(subprocess.run, f"taskkill /f /im {proc_kill}", shell=True, capture_output=True)
            return {"status": "SUCCESS", "message": f"Closed process '{proc_kill}'."}
        except Exception as e:
            return {"status": "FAILED", "error": str(e)}

    async def _focus_window(self, target_name: str) -> Dict[str, Any]:
        hwnd = await self._wait_for_window_ready(target_name, max_wait_sec=2.0)
        if hwnd:
            await asyncio.to_thread(self._sync_force_focus, hwnd)
            return {"status": "SUCCESS", "message": f"Focused window HWND {hwnd}."}
        return {"status": "FAILED", "message": "Window not found."}

    async def _type_text(self, text: str, target_name: Optional[str] = None) -> Dict[str, Any]:
        if not text:
            return {"status": "FAILED", "message": "No text provided to type."}

        target_app = target_name or "notepad"
        hwnd = await self._wait_for_window_ready(target_app, max_wait_sec=2.5)

        print(f"⌨️ [OS Controller] Typing text via background thread: '{text}'")
        await asyncio.to_thread(self._sync_paste_text, hwnd, text)

        return {"status": "SUCCESS", "message": f"Typed text: '{text}'"}

    async def _press_hotkey(self, hotkey_str: str) -> Dict[str, Any]:
        if not hotkey_str:
            return {"status": "FAILED", "message": "No hotkey provided."}
        
        def _sync_hotkey():
            keys = [k.strip().lower() for k in hotkey_str.split('+')]
            pyautogui.hotkey(*keys)

        await asyncio.to_thread(_sync_hotkey)
        return {"status": "SUCCESS", "message": f"Pressed keys: {hotkey_str}"}

AgentRegistry.register(OSControllerAgent())