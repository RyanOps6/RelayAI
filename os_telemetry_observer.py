import time
import json
import asyncio
import redis
import win32gui
from pywinauto import Desktop


class OSTelemetryObserver:
    def __init__(self, redis_host="localhost", redis_port=6379):
        try:
            self.r = redis.Redis(host=redis_host, port=redis_port, db=0, decode_responses=True)
            self.r.ping()
            print("👁️ [OS Telemetry] Connected to Redis successfully.")
        except Exception as e:
            print(f"⚠️ [OS Telemetry] Redis Connection Warning: {e}")
            self.r = None

    def get_desktop_state(self) -> dict:
        """Performs a fast UIA Desktop scan to capture active windows AND modal pop-up dialogs."""
        # 1. Get active foreground window via Win32 for instant handle resolution
        fg_hwnd = win32gui.GetForegroundWindow()
        active_title = win32gui.GetWindowText(fg_hwnd) if fg_hwnd else ""

        # 2. Perform UIA Desktop Scan for all top-level visible windows & dialogs
        open_windows = []
        try:
            uia_desktop = Desktop(backend="uia")
            for win in uia_desktop.windows(visible_only=True):
                try:
                    title = win.window_text().strip()
                    # Filter out empty or invisible systemic handles
                    if title and title not in open_windows:
                        open_windows.append(title)
                except Exception:
                    continue
        except Exception as e:
            print(f"⚠️ [OS Telemetry] UIA scan exception: {e}")

        return {
            "active_window": active_title,
            "open_windows": open_windows,
            "timestamp": time.time()
        }

    async def start_monitoring(self):
        """Asynchronous background loop that streams UIA telemetry to Redis every 1 second."""
        print("👁️ [OS Telemetry] Observer active (UIA-Enabled). Streaming desktop state to Redis...")
        while True:
            try:
                state = self.get_desktop_state()
                if self.r:
                    self.r.set("os_telemetry_state", json.dumps(state))
            except Exception as e:
                print(f"⚠️ [OS Telemetry] Loop exception: {e}")
            
            await asyncio.sleep(1.0)


if __name__ == "__main__":
    observer = OSTelemetryObserver()
    asyncio.run(observer.start_monitoring())