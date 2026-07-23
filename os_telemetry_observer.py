import json
import time
import asyncio
import win32gui
import win32process
import psutil
from redis_task_ledger import TaskLedger

class OSTelemetryObserver:
    def __init__(self):
        self.ledger = TaskLedger()

    def get_open_windows(self):
        """Enumerates all currently open, visible desktop windows."""
        open_windows = []
        
        def enum_windows_callback(hwnd, extra):
            if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd):
                title = win32gui.GetWindowText(hwnd)
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                try:
                    proc = psutil.Process(pid)
                    proc_name = proc.name()
                except Exception:
                    proc_name = "unknown"
                
                # Exclude internal Windows system surfaces
                if title not in ["Program Manager", "Settings", ""]:
                    open_windows.append({
                        "hwnd": hwnd,
                        "title": title,
                        "process": proc_name
                    })
        
        win32gui.EnumWindows(enum_windows_callback, None)
        return open_windows

    def get_active_window(self):
        """Gets the focused foreground window."""
        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return {}
        title = win32gui.GetWindowText(hwnd)
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        try:
            proc = psutil.Process(pid)
            proc_name = proc.name()
        except Exception:
            proc_name = "unknown"
        return {"hwnd": hwnd, "title": title, "process": proc_name}

    async def update_telemetry(self):
        """Pushes the current OS state snapshot to Redis."""
        active = self.get_active_window()
        all_windows = self.get_open_windows()
        
        telemetry_data = {
            "active_window": active,
            "open_windows": all_windows,
            "timestamp": time.time()
        }
        
        # Store live state snapshot in Redis memory
        await self.ledger.redis.set("os:telemetry", json.dumps(telemetry_data))

    async def start_monitoring(self):
        """Continuous lightweight monitoring loop."""
        print("👁️ [OS Telemetry] Observer active. Streaming desktop state to Redis...")
        while True:
            try:
                await self.update_telemetry()
            except Exception as e:
                print(f"⚠️ [OS Telemetry Error]: {e}")
            await asyncio.sleep(0.5)  # 500ms refresh loop