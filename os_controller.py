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
    target: Optional[str] = Field(default=None, description="App name or window title (e.g. 'notepad', 'vlc', 'steam', 'roblox', 'chrome')")
    text: Optional[str] = Field(default=None, description="Text string to type into active window")
    hotkey: Optional[str] = Field(default=None, description="Keyboard shortcut (e.g., 'alt+f4', 'ctrl+s', 'enter', 'win')")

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

    # --- Synchronous Win32 & System Helpers (Offloaded via asyncio.to_thread) ---

    def _sync_find_hwnd(self, target_name: str) -> Optional[int]:
        """Searches top-level visible Win32 windows for matching title or app keyword."""
        target_lower = target_name.lower().strip() if target_name else ""
        if not target_lower:
            return None
            
        found_hwnd = None

        def enum_windows_callback(hwnd, extra):
            nonlocal found_hwnd
            if win32gui.IsWindowVisible(hwnd):
                title = win32gui.GetWindowText(hwnd).lower()
                if title and target_lower in title:
                    found_hwnd = hwnd
                    return False
            return True

        try:
            win32gui.EnumWindows(enum_windows_callback, None)
        except Exception:
            pass

        return found_hwnd

    def _sync_force_focus(self, hwnd: int) -> bool:
        """Bypasses Windows SetForegroundWindow restrictions using the Win32 Alt-key trick."""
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
        """Forces window focus, clicks window center, and pastes text via clipboard."""
        if hwnd:
            self._sync_force_focus(hwnd)
            rect = win32gui.GetWindowRect(hwnd)
            left, top, right, bottom = rect
            width = right - left
            height = bottom - top
            center_x = left + (width // 2)
            center_y = top + (height // 2) + 20
            
            print(f"🖱️ [OS Controller] Clicking center ({center_x}, {center_y}) for active cursor...")
            pyautogui.click(center_x, center_y)

        pyperclip.copy(text)
        pyautogui.hotkey('ctrl', 'v')

    def _resolve_binary_path(self, app_name: str) -> str:
        """Dynamically resolves absolute binary paths using Registry, Start Menu, and System paths."""
        app_clean = app_name.lower().strip().replace(" ", "")
        
        # Standard native built-ins
        known_builtins = {
            "notepad": "notepad.exe",
            "calculator": "calc.exe",
            "calc": "calc.exe",
            "cmd": "cmd.exe",
            "commandprompt": "cmd.exe",
            "explorer": "explorer.exe",
            "powershell": "powershell.exe"
        }
        if app_clean in known_builtins:
            return known_builtins[app_clean]

        # 1. Scan Windows Registry (App Paths)
        for hkey in [winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER]:
            try:
                base_path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
                with winreg.OpenKey(hkey, base_path) as key:
                    num_subkeys = winreg.QueryInfoKey(key)[0]
                    for i in range(num_subkeys):
                        subkey_name = winreg.EnumKey(key, i)
                        if app_clean in subkey_name.lower().replace(" ", ""):
                            with winreg.OpenKey(key, subkey_name) as subkey:
                                path, _ = winreg.QueryValueEx(subkey, "")
                                if path and os.path.exists(path):
                                    return path
            except Exception:
                continue

        # 2. Scan Windows Start Menu shortcuts (.lnk files)
        start_menu_dirs = [
            os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs"),
            os.path.join(os.environ.get("PROGRAMDATA", ""), r"Microsoft\Windows\Start Menu\Programs")
        ]

        for directory in start_menu_dirs:
            if not os.path.exists(directory):
                continue
            for root, _, files in os.walk(directory):
                for file in files:
                    if file.lower().endswith(".lnk") and app_clean in file.lower().replace(" ", ""):
                        shortcut_path = os.path.join(root, file)
                        try:
                            import win32com.client
                            shell = win32com.client.Dispatch("WScript.Shell")
                            shortcut = shell.CreateShortCut(shortcut_path)
                            target_path = shortcut.TargetPath
                            if target_path and os.path.exists(target_path):
                                return target_path
                        except Exception:
                            pass

        # 3. Common Application Search Locations (Roblox, Steam, Chrome, VSCode, VLC)
        local_app = os.environ.get("LOCALAPPDATA", r"C:\Users\Public")
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")

        search_roots = [
            os.path.join(local_app, "Programs"),
            os.path.join(local_app, "Roblox"),
            os.path.join(pf86, "Steam"),
            os.path.join(pf, "Steam"),
            os.path.join(pf, "VideoLAN", "VLC"),
            os.path.join(pf86, "VideoLAN", "VLC"),
            os.path.join(pf, "Google", "Chrome", "Application"),
            os.path.join(pf86, "Google", "Chrome", "Application")
        ]

        for root in search_roots:
            if not os.path.exists(root):
                continue
            for dirpath, _, filenames in os.walk(root):
                for f in filenames:
                    if f.lower().endswith(".exe"):
                        f_clean = f.lower().replace(" ", "")
                        if app_clean in f_clean or f_clean.startswith(app_clean):
                            return os.path.join(dirpath, f)

        # Fallback to execution via system PATH
        return f"{app_name}.exe"

    # --- Async Non-Blocking Orchestration Methods ---

    async def _wait_for_window_ready(self, target_name: str, max_wait_sec: float = 4.0) -> Optional[int]:
        """Polls Win32 handles until target window frame is rendered and active."""
        start_time = asyncio.get_event_loop().time()
        while (asyncio.get_event_loop().time() - start_time) < max_wait_sec:
            hwnd = await asyncio.to_thread(self._sync_find_hwnd, target_name)
            if hwnd:
                return hwnd
            await asyncio.sleep(0.2)
        return None

    async def execute(self, state: Dict[str, Any], action_params: OSControllerParams) -> Dict[str, Any]:
        action = (action_params.action_name or "auto").lower().strip()
        target = action_params.target or ""
        text = action_params.text or ""
        hotkey = action_params.hotkey or ""

        print(f"⚡ [OS Controller] Action: '{action}' | Target: '{target}' | Text: '{text}' | Hotkey: '{hotkey}'")

        # Smart Compound Handler: Launch + Type in one seamless local pass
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
        """Executes composite tasks cleanly."""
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

        # 1. Check if application is already open
        hwnd = await asyncio.to_thread(self._sync_find_hwnd, app_name)
        if hwnd:
            print(f"ℹ️ [OS Controller] '{app_name}' is ALREADY OPEN. Bringing HWND {hwnd} to focus.")
            await asyncio.to_thread(self._sync_force_focus, hwnd)
            return {"status": "SUCCESS", "message": f"Focused open window for '{app_name}'."}

        # 2. Dynamically resolve executable path
        resolved_path = await asyncio.to_thread(self._resolve_binary_path, app_name)
        print(f"🚀 [OS Controller] Resolved executable path: '{resolved_path}'")

        # 3. Launch Application
        try:
            if os.path.isabs(resolved_path) and os.path.exists(resolved_path):
                os.startfile(resolved_path)
            else:
                proc = subprocess.Popen(resolved_path, shell=True, stderr=subprocess.PIPE)
                await asyncio.sleep(0.3)
                if proc.poll() is not None and proc.returncode != 0:
                    err_msg = proc.stderr.read().decode('utf-8', errors='ignore') if proc.stderr else "Unknown launch error"
                    return {"status": "FAILED", "error": f"Could not launch '{app_name}'. Error: {err_msg.strip()}"}
        except Exception as err:
            return {"status": "FAILED", "error": f"Failed to launch '{app_name}': {str(err)}"}

        # 4. Telemetry Verification: Wait & Confirm Window Creation
        print(f"⏳ [OS Controller] Verifying window creation for '{app_name}'...")
        hwnd = await self._wait_for_window_ready(app_name, max_wait_sec=4.0)

        if hwnd:
            await asyncio.to_thread(self._sync_force_focus, hwnd)
            print(f"✅ [OS Controller] Verified ready window for '{app_name}' (HWND {hwnd}).")
            return {"status": "SUCCESS", "message": f"Successfully launched '{app_name}'."}

        # Failure reporting if no window frame appeared
        print(f"❌ [OS Controller] Verification Failed: No visible window for '{app_name}' after launch.")
        return {"status": "FAILED", "error": f"Process launched, but no window for '{app_name}' appeared on screen."}

    async def _close_app(self, target_name: str) -> Dict[str, Any]:
        target_lower = target_name.lower().strip() if target_name else "notepad"
        
        # 1. Attempt Win32 WM_CLOSE
        hwnd = await asyncio.to_thread(self._sync_find_hwnd, target_lower)
        if hwnd:
            win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
            await asyncio.sleep(0.3)
            return {"status": "SUCCESS", "message": f"Closed window for '{target_name}'."}

        # 2. Process Taskkill Fallback
        proc_kill = f"{target_lower}.exe"
        try:
            await asyncio.to_thread(subprocess.run, f"taskkill /f /im {proc_kill}", shell=True, capture_output=True)
            return {"status": "SUCCESS", "message": f"Closed process '{proc_kill}'."}
        except Exception as e:
            return {"status": "FAILED", "error": f"Could not close '{target_name}': {str(e)}"}

    async def _focus_window(self, target_name: str) -> Dict[str, Any]:
        hwnd = await self._wait_for_window_ready(target_name, max_wait_sec=2.0)
        if hwnd:
            await asyncio.to_thread(self._sync_force_focus, hwnd)
            return {"status": "SUCCESS", "message": f"Focused window HWND {hwnd}."}
        return {"status": "FAILED", "error": f"Could not find open window for '{target_name}'."}

    async def _type_text(self, text: str, target_name: Optional[str] = None) -> Dict[str, Any]:
        if not text:
            return {"status": "FAILED", "error": "No text provided to type."}

        target_app = target_name or "notepad"
        hwnd = await self._wait_for_window_ready(target_app, max_wait_sec=2.5)

        print(f"⌨️ [OS Controller] Typing text via background thread: '{text}'")
        await asyncio.to_thread(self._sync_paste_text, hwnd, text)

        return {"status": "SUCCESS", "message": f"Typed text: '{text}'"}

    async def _press_hotkey(self, hotkey_str: str) -> Dict[str, Any]:
        if not hotkey_str:
            return {"status": "FAILED", "error": "No hotkey string provided."}
        
        def _sync_hotkey():
            keys = [k.strip().lower() for k in hotkey_str.split('+')]
            pyautogui.hotkey(*keys)

        await asyncio.to_thread(_sync_hotkey)
        return {"status": "SUCCESS", "message": f"Pressed hotkeys: '{hotkey_str}'"}

AgentRegistry.register(OSControllerAgent())