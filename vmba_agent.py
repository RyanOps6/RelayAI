import os
import sys
import random
import json
import asyncio
from dotenv import load_dotenv
from livekit import agents
from livekit.agents import AgentSession, Agent, JobContext, RunContext, function_tool, inference
from livekit.plugins import openai, groq, silero
from redis_task_ledger import TaskLedger
from graph_engine import run_orchestrator_task
from os_telemetry_observer import OSTelemetryObserver
import os_controller

load_dotenv()

groq_key = os.getenv("GROQ_API_KEY")
nvidia_key = os.getenv("NVIDIA_API_KEY_P") or os.getenv("NVIDIA_API_KEY")

if not groq_key or "your_" in groq_key:
    print("❌ ERROR: GROQ_API_KEY is missing in .env!")
    sys.exit(1)

if not nvidia_key:
    print("❌ ERROR: NVIDIA_API_KEY (or NVIDIA_API_KEY_P) is missing in .env!")
    sys.exit(1)

# --- Tool 1: Desktop Action Dispatcher ---
@function_tool
async def execute_desktop_task(context: RunContext, goal: str) -> str:
    """Dispatches any computer desktop action (open/close apps, type text, hotkeys) to the orchestrator.

    Args:
        goal: Clean goal string to execute on the desktop.
    """
    task_id = str(random.randint(1000, 9999))
    print(f"\n🚀 [VMBA Tool Triggered] Dispatching Task #{task_id}: '{goal}'")
    
    asyncio.create_task(run_orchestrator_task(task_id, goal))
    return f"Task #{task_id} queued for '{goal}'. Tell the user politely in 1 short sentence."


# --- Tool 2: Instant OS Telemetry Inspector ---
@function_tool
async def check_desktop_status(context: RunContext, query: str) -> str:
    """Inspects live Windows OS desktop telemetry and open applications.

    Args:
        query: Application or status query.
    """
    ledger = TaskLedger()
    telemetry_raw = await ledger.redis.get("os:telemetry")
    
    open_apps_str = "None"
    active_win = "Unknown"
    
    if telemetry_raw:
        telemetry = json.loads(telemetry_raw)
        windows = telemetry.get("open_windows", [])
        open_apps = list(set([w.get("title", "") for w in windows if w.get("title")]))
        open_apps_str = ", ".join(open_apps[:5]) if open_apps else "No visible windows"
        active_win = telemetry.get("active_window", {}).get("title", "None")

    return f"Focused: '{active_win}'. Open: [{open_apps_str}]."


async def entrypoint(ctx: JobContext):
    print(f"🎙️ [VMBA Gateway] Connecting to LiveKit Room: {ctx.room.name}...")
    await ctx.connect()
    print("✅ [VMBA Gateway] Connected successfully.")

    ledger = TaskLedger()
    observer = OSTelemetryObserver()
    asyncio.create_task(observer.start_monitoring())

    # 1. Fast Whisper STT via Groq
    stt_provider = groq.STT(model="whisper-large-v3-turbo", api_key=groq_key)
    
    # 2. Voice Gateway LLM: Llama 3.1 8B on NVIDIA NIM (High-Speed Streaming)
    llm_provider = openai.LLM(
        model="meta/llama-3.1-8b-instruct",
        base_url="https://integrate.api.nvidia.com/v1",
        api_key=nvidia_key,
        temperature=0.1,
    )
    
    # 3. Cartesia TTS & Silero VAD
    tts_provider = inference.TTS("cartesia/sonic-3")
    vad_provider = silero.VAD.load()

    session = AgentSession(
        stt=stt_provider,
        llm=llm_provider,
        tts=tts_provider,
        vad=vad_provider,
    )

    # Event-Driven Task Feedback
    async def handle_voice_event(event_data: dict):
        status = event_data.get("status", "")
        agent_id = event_data.get("current_agent", "")
        desc = event_data.get("step_description", "")

        if status == "COMPLETED" and agent_id == "evaluator":
            print(f"📢 [Voice Alert] Task completed: '{desc}'")
            await session.say(f"Done! '{desc}' is finished.", add_to_chat_ctx=False)
        elif status == "FAILED":
            print(f"❌ [Voice Alert] Task failed: '{desc}'")
            await session.say("Sorry, I ran into an issue with that task.", add_to_chat_ctx=False)

    asyncio.create_task(ledger.listen_for_events(handle_voice_event))

    system_instructions = (
        "You are VMBA, a warm, polite, and fast voice copilot for Windows.\n"
        "Talk naturally like a helpful friend (1 short sentence max per response).\n\n"
        "STRICT TOOL RULES:\n"
        "1. Whenever the user requests a desktop action (open/close apps, type text, hotkeys, etc.), call 'execute_desktop_task' ONCE with their goal string.\n"
        "2. Do not invent custom formatting or extra tool calls.\n"
        "3. Only call 'check_desktop_status' if explicitly asked about open windows or status."
    )

    await session.start(
        room=ctx.room,
        agent=Agent(
            instructions=system_instructions,
            tools=[execute_desktop_task, check_desktop_status]
        ),
    )

    await session.say("Hello! I'm VMBA, ready for your Windows commands.", add_to_chat_ctx=False)

if __name__ == "__main__":
    agents.cli.run_app(agents.WorkerOptions(entrypoint_fnc=entrypoint))