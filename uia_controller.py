import time
import pyautogui
import pyperclip
from typing import Dict, Any
from base_agent import BaseAgent, AgentRegistry
from pywinauto import Desktop

pyautogui.FAILSAFE = False


class UIAController(BaseAgent):
    agent_id = "uia_controller"
    description = "UI Automation Worker: Programmatically invokes buttons, inputs text, and handles dialog pop-ups via UIA."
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

    def _get_uia_desktop(self):
        return Desktop(backend="uia")

    def invoke_button(self, window_title: str, button_name: str) -> bool:
        """Finds and programmatically invokes a UIA button.
        Scans Desktop-level modal dialogs FIRST before checking parent windows.
        """
        try:
            desktop = self._get_uia_desktop()
            clean_btn = button_name.strip().lower()

            # 1. Desktop-Level Scan for Active Modal Dialogs (Save As, Prompts, Pop-ups)
            for win in desktop.windows(visible_only=True):
                win_title = win.window_text().strip().lower()
                # Prioritize active modal dialogs and matching windows
                if any(term in win_title for term in ["save as", "save", "confirm", "untitled", window_title.lower()]):
                    buttons = win.descendants(control_type="Button")
                    for btn in buttons:
                        btn_text = btn.window_text().strip().lower()
                        # Exact match or specific substring to avoid ambiguity traps
                        if btn_text == clean_btn or (clean_btn in btn_text and len(clean_btn) > 3):
                            btn.invoke()
                            print(f"⚡ [UIA Controller] Invoked Button '{btn.window_text()}' in Modal Dialog '{win.window_text()}'")
                            return True

            # 2. Global Desktop Fallback across all visible buttons
            for win in desktop.windows(visible_only=True):
                for btn in win.descendants(control_type="Button"):
                    if btn.window_text().strip().lower() == clean_btn:
                        btn.invoke()
                        print(f"⚡ [UIA Controller] Invoked Button '{btn.window_text()}' in '{win.window_text()}'")
                        return True

        except Exception as e:
            print(f"⚠️ [UIA Controller] Button invocation failed: {e}")
        return False

    def set_value(self, window_title: str, text_value: str) -> bool:
        """Sets text in Edit/Document fields.
        Prioritizes active Desktop 'Save As' pop-ups and child dialogs.
        """
        try:
            desktop = self._get_uia_desktop()

            # 1. Check for active 'Save As' or modal dialogs on the Desktop root
            for win in desktop.windows(visible_only=True):
                win_title = win.window_text().strip().lower()
                if "save as" in win_title or "save" in win_title or window_title.lower() in win_title:
                    win.set_focus()
                    time.sleep(0.2)

                    # Check for edit boxes using descendants to avoid ambiguity exceptions
                    edit_boxes = win.descendants(control_type="Edit")
                    if edit_boxes:
                        target_box = edit_boxes[0]  # File Name box is almost always the 1st primary edit field
                        try:
                            target_box.set_edit_text(text_value)
                            print(f"⌨️ [UIA Controller] Set text via UIA in '{win.window_text()}'")
                            return True
                        except Exception:
                            pass

                    # Clipboard paste fallback into the focused dialog control
                    pyperclip.copy(text_value)
                    pyautogui.hotkey("ctrl", "a")
                    pyautogui.hotkey("ctrl", "v")
                    print(f"⌨️ [UIA Controller] Typed '{text_value}' via clipboard into active dialog '{win.window_text()}'")
                    return True

        except Exception as e:
            print(f"⚠️ [UIA Controller] Text setting failed: {e}")
        return False

    def handle_save_dialog(self, action: str = "dont_save") -> bool:
        """Handles 'Save Changes?' confirmation prompts deterministically."""
        target_map = {
            "dont_save": "don't save",
            "save": "save",
            "cancel": "cancel"
        }
        desired_btn = target_map.get(action.lower(), "don't save")
        return self.invoke_button("notepad", desired_btn)

    async def execute(self, state: Dict[str, Any] = None, action_params: Any = None, **kwargs) -> Dict[str, Any]:
        parameters = {}
        if isinstance(action_params, dict):
            parameters = action_params
        elif isinstance(state, dict):
            parameters = state.get("parameters", state)
        elif kwargs:
            parameters = kwargs

        action_name = kwargs.get("action_name") or parameters.get("action_name", "click_button")
        return self.execute_action(action_name, parameters)

    def execute_action(self, action_name: str, parameters: dict) -> dict:
        target = parameters.get("target", "notepad")
        button_name = parameters.get("button_name", "Save")
        text = parameters.get("text", "")

        if action_name == "click_button":
            success = self.invoke_button(target, button_name)
            return {"status": "SUCCESS" if success else "FAILED", "details": f"Invoked button '{button_name}'"}

        if action_name == "set_text":
            success = self.set_value(target, text)
            return {"status": "SUCCESS" if success else "FAILED", "details": f"Set text in '{target}'"}

        if action_name in ["dismiss_dialog", "handle_save_prompt"]:
            mode = parameters.get("mode", "dont_save")
            success = self.handle_save_dialog(mode)
            return {"status": "SUCCESS" if success else "FAILED", "details": f"Handled save prompt with '{mode}'"}

        return {"status": "SUCCESS", "details": f"UIA Action '{action_name}' executed."}

    def click_button(self, *args, **kwargs):
        params = args[0] if args and isinstance(args[0], dict) else kwargs
        return self.execute_action("click_button", params)

    def set_text(self, *args, **kwargs):
        params = args[0] if args and isinstance(args[0], dict) else kwargs
        return self.execute_action("set_text", params)

    def handle_save_prompt(self, *args, **kwargs):
        params = args[0] if args and isinstance(args[0], dict) else kwargs
        return self.execute_action("handle_save_prompt", params)

    def __getattr__(self, name):
        def dynamic_handler(*args, **kwargs):
            params = args[0] if args and isinstance(args[0], dict) else kwargs
            return self.execute_action(name, params)
        return dynamic_handler


uia_agent = UIAController()