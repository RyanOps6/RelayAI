# 🎙️ VMBA - Voice-Managed Windows Automation Copilot

VMBA (Voice-Managed Building Agent / Sofia Copilot) is an asynchronous, voice-first AI system designed for real-time Windows desktop control and multi-worker automation. 

By integrating **LiveKit Voice Gateway**, **NVIDIA Llama 3.1**, **Windows UI Automation (UIA)**, **Win32 APIs**, and **Redis Task Streaming**, VMBA translates natural conversational voice commands into precise OS lifecycle actions, programmatic UI clicks, and PowerShell operations.

---

## 🏗️ System Architecture

VMBA follows a decoupled, agentic architecture separating voice gateway management from task planning and background worker dispatching:


```

```
              ┌────────────────────────┐
              │    User Voice Input    │
              └───────────┬────────────┘
                          │
                          ▼
            ┌──────────────────────────┐
            │   vmba_agent.py Gateway  │  <── (Non-blocking LiveKit Session)
            └─────────────┬────────────┘
                          │
                          ▼
         ┌────────────────────────────────┐
         │ graph_engine.py (Orchestrator) │
         └──────┬──────────────────┬──────┘
                │                  │
                ▼                  ▼
┌──────────────────────┐    ┌───────────────────────────────────┐
│  planner.py Router   │    │ AgentRegistry Worker Execution    │
│ (NVIDIA Llama-3.1-8b)│    ├───────────────────────────────────┤
└──────────────────────┘    │ 🔹 os_controller  (Win32 Lifecycle)│
                            │ 🔹 uia_controller (UIA/UI Clicks) │
                            │ 🔹 cli_controller (PowerShell/CRUD)│
                            └─────────────────┬─────────────────┘
                                              │
                                              ▼
                             ┌─────────────────────────────────┐
                             │ redis_task_ledger.py Pub/Sub    │ ──> (Real-time Voice
                             └─────────────────────────────────┘      Alerts to User)

```

```

---

## ✨ Core Features

* 🎙️ **Real-time Voice Gateway (`vmba_agent.py`)**
  * Powered by LiveKit Agents, Groq Whisper STT, NVIDIA Llama-3.1-8b LLM, Cartesia Sonic TTS, and Silero VAD.
  * Non-blocking design: Voice interaction remains alive while background tasks execute.
  * Idempotency check via Redis to prevent double-execution of duplicate commands.

* 🧠 **Multi-Worker Router (`planner.py` & `schemas.py`)**
  * Parses natural language instructions into structured execution steps (`ExecutionPlan`).
  * Automatically assigns sub-tasks to specialized workers depending on task context.

* 🔌 **Dynamic Agent Registry (`base_agent.py`)**
  * Centralized registry (`AgentRegistry`) enabling decoupled registration and worker discovery.

* 🖥️ **Win32 Window Manager (`os_controller.py`)**
  * Application launching (`launch_app`) with automatic registry and path resolution.
  * Window handle (HWND) focus management with Windows lock-bypass tricks.
  * Safe application termination (`close_app`) via direct `WM_CLOSE` signals.

* ⚡ **UI Automation Engine (`uia_controller.py`)**
  * Direct Desktop-level scanning for modal pop-ups and dialog prompts (e.g., *Save As*, *Confirm*).
  * Programmatic UIA button invocation (`invoke_button`) and edit control text input (`set_value`).

* 💻 **PowerShell CLI Controller (`cli_controller.py`)**
  * Direct execution of background commands, file creation/deletion, and process termination.

* 👁️ **Live Telemetry & Event Feedback (`os_telemetry_observer.py` & `redis_task_ledger.py`)**
  * Stream live active desktop states (foreground title & open windows) into Redis every second.
  * Publish task status completions and failures over Redis Pub/Sub back to the voice agent.

---

## 📁 Repository Structure


```

├── base_agent.py             # BaseAgent interface & AgentRegistry class
├── cli_controller.py         # PowerShell CLI worker agent
├── os_controller.py          # Win32 OS lifecycle worker agent
├── uia_controller.py         # Pywinauto UI Automation worker agent
├── planner.py                # NVIDIA Llama 3.1-powered action planner
├── graph_engine.py           # Task Orchestrator (planner_node, dispatcher_node, evaluator_node)
├── vmba_agent.py             # Primary LiveKit Voice Gateway entry point
├── os_telemetry_observer.py  # Background UIA telemetry scanner streaming to Redis
├── redis_task_ledger.py      # Async Redis task ledger for pub/sub voice events
├── schemas.py                # Pydantic schemas for Step and ExecutionPlan
└── requirements.txt          # Python dependencies

```

---

## 🛠️ Requirements & Dependencies

* **OS:** Windows 10 / 11
* **Python:** 3.10+
* **External Services:**
  * **Redis Server** (running locally on port `6379`)
  * **Groq API Key** (for Whisper STT)
  * **NVIDIA API Key** (for Llama 3.1 LLM)
  * **LiveKit Server Cloud/Self-hosted credentials**

### Python Packages (`requirements.txt`)
* `livekit-agents`
* `livekit-plugins-groq`
* `livekit-plugins-openai`
* `livekit-plugins-silero`
* `redis`
* `pydantic`
* `python-dotenv`
* `pywin32`
* `pywinauto`
* `pyautogui`
* `psutil`

---

## 🚀 Setup & Installation

1. **Clone the repository:**
   ```powershell
   git clone [https://github.com/your-username/VMBA.git](https://github.com/your-username/VMBA.git)
   cd VMBA

```

2. **Set up a Virtual Environment:**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1

```


3. **Install Dependencies:**
```powershell
pip install -r requirements.txt

```


4. **Environment Configuration (`.env`):**
Create a `.env` file in the root directory:
```env
GROQ_API_KEY=your_groq_api_key
NVIDIA_API_KEY=your_nvidia_api_key
REDIS_HOST=localhost
REDIS_PORT=6379
LIVEKIT_URL=your_livekit_url
LIVEKIT_API_KEY=your_livekit_api_key
LIVEKIT_API_SECRET=your_livekit_api_secret

```


5. **Start Redis Server:**
Ensure your local Redis server is active on `localhost:6379`.

---

## 🎯 Running the System

Start the LiveKit Voice Gateway worker:

```powershell
python vmba_agent.py dev

```

Once connected to your LiveKit room:

* Speak conversational prompts or command explicit Windows actions (e.g., *"Open Notepad"*, *"Type Hello World in file name"*, *"Close Notepad"*).
* VMBA will acknowledge the task, execute background steps across the OS/UIA workers, and announce task completion when done.

```

```
