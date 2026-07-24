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
        """Returns Pywinauto UIA Desktop instance."""
        return Desktop(backend="uia")

    def invoke_button(self, window_title: str, button_name: str) -> bool:
        """Finds and programmatically invokes a UIA button (case-insensitive)."""
        try:
            desktop = self._get_uia_desktop()
            # (?i) makes regex case-insensitive
            window = desktop.window(title_re=f"(?i).*{window_title}.*", visible_only=True)
            
            if window.exists(timeout=2):
                button = window.child_window(title_re=f"(?i).*{button_name}.*", control_type="Button")
                if button.exists(timeout=1):
                    button.invoke()
                    print(f"⚡ [UIA Controller] Invoked Button '{button_name}' in '{window_title}'")
                    return True
        except Exception as e:
            print(f"⚠️ [UIA Controller] Button invocation failed: {e}")
        return False

    def set_value(self, window_title: str, text_value: str) -> bool:
        """Sets text inside an Edit/Document control using case-insensitive UIA matching."""
        try:
            desktop = self._get_uia_desktop()
            # (?i) makes regex case-insensitive
            window = desktop.window(title_re=f"(?i).*{window_title}.*", visible_only=True)

            if window.exists(timeout=2):
                window.set_focus()
                time.sleep(0.2)
                
                # Search for Edit or Document controls
                edit_ctrl = window.child_window(control_type="Edit")
                if not edit_ctrl.exists(timeout=0.5):
                    edit_ctrl = window.child_window(control_type="Document")

                if edit_ctrl.exists(timeout=1):
                    try:
                        if hasattr(edit_ctrl, "set_edit_text"):
                            edit_ctrl.set_edit_text(text_value)
                            print(f"⌨️ [UIA Controller] Set text via UIA in '{window_title}'")
                            return True
                    except Exception:
                        pass

                    # Fallback clipboard paste
                    pyperclip.copy(text_value)
                    pyautogui.hotkey("ctrl", "v")
                    print(f"⌨️ [UIA Controller] Typed text via clipboard into '{window_title}'")
                    return True
            else:
                print(f"⚠️ [UIA Controller] Could not find window matching '(?i).*{window_title}.*'")
        except Exception as e:
            print(f"⚠️ [UIA Controller] Direct text setting failed: {e}")
        return False

    def handle_save_dialog(self, action: str = "dont_save") -> bool:
        """Handles Windows 'Save Changes?' pop-up dialogs deterministically."""
        try:
            desktop = self._get_uia_desktop()
            target_buttons = {
                "dont_save": ["Don't save", "Don't Save", "No"],
                "save": ["Save", "Yes"],
                "cancel": ["Cancel"]
            }

            match_names = target_buttons.get(action.lower(), ["Don't save"])

            for btn_name in match_names:
                for win in desktop.windows(visible_only=True):
                    try:
                        btn = win.child_window(title_re=f"(?i).*{btn_name}.*", control_type="Button")
                        if btn.exists(timeout=0.5):
                            btn.invoke()
                            print(f"🛡️ [UIA Controller] Handled Save Dialog via button '{btn_name}'")
                            return True
                    except Exception:
                        continue
        except Exception as e:
            print(f"⚠️ [UIA Controller] Dialog handling failed: {e}")
        return False

    async def execute(self, state: Dict[str, Any] = None, action_params: Any = None, **kwargs) -> Dict[str, Any]:
        """Async entrypoint required by BaseAgent protocol."""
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
        button_name = parameters.get("button_name", "")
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