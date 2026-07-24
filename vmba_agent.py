import os
import sys
import random
import json
import hashlib
import asyncio
from dotenv import load_dotenv
from livekit import agents
from livekit.agents import AgentSession, Agent, JobContext, RunContext, function_tool, inference
from livekit.plugins import openai, groq, silero
from redis_task_ledger import TaskLedger
from graph_engine import run_orchestrator_task
from os_telemetry_observer import OSTelemetryObserver
import os_controller
import uia_controller 
import cli_controller  

load_dotenv()

groq_key = os.getenv("GROQ_API_KEY")
nvidia_key = os.getenv("NVIDIA_API_KEY_P") or os.getenv("NVIDIA_API_KEY")

if not groq_key or "your_" in groq_key:
    print("❌ ERROR: GROQ_API_KEY is missing in .env!")
    sys.exit(1)

if not nvidia_key:
    print("❌ ERROR: NVIDIA_API_KEY (or NVIDIA_API_KEY_P) is missing in .env!")
    sys.exit(1)


@function_tool
async def execute_desktop_task(context: RunContext, goal: str) -> str:
    """Dispatches EXPLICIT Windows desktop commands.

    CRITICAL RULE: ONLY invoke this tool if the user explicitly orders a desktop 
    action (e.g., 'open notepad', 'close chrome', 'type hello', 'save file').
    NEVER invoke this tool for general questions, greetings ('who are you', 'hi'), 
    or conversational chat!

    Args:
        goal: Clean desktop goal command string to execute.
    """
    ledger = TaskLedger()

    goal_hash = hashlib.md5(goal.lower().strip().encode()).hexdigest()
    dedup_key = f"task:dedup:{goal_hash}"

    is_duplicate = await ledger.redis.get(dedup_key)
    if is_duplicate:
        print(f"🛡️ [Redis Idempotency] Dropped duplicate voice tool trigger for: '{goal}'")
        return f"Task for '{goal}' is already executing."

    await ledger.redis.set(dedup_key, "1", ex=3)

    task_id = str(random.randint(1000, 9999))
    print(f"\n🚀 [VMBA Tool Triggered] Dispatching Task #{task_id}: '{goal}'")

    asyncio.create_task(run_orchestrator_task(task_id, goal))
    return f"Task #{task_id} queued for '{goal}'."


@function_tool
async def check_desktop_status(context: RunContext, query: str) -> str:
    """Inspects live Windows OS desktop telemetry."""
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

    stt_provider = groq.STT(model="whisper-large-v3-turbo", api_key=groq_key)
    llm_provider = openai.LLM(
        model="meta/llama-3.1-8b-instruct",
        base_url="https://integrate.api.nvidia.com/v1",
        api_key=nvidia_key,
        temperature=0.1,
    )
    tts_provider = inference.TTS("cartesia/sonic-3")
    vad_provider = silero.VAD.load()

    session = AgentSession(
        stt=stt_provider,
        llm=llm_provider,
        tts=tts_provider,
        vad=vad_provider,
    )

    async def handle_voice_event(event_data: dict):
        status = event_data.get("status", "")
        agent_id = event_data.get("current_agent", "")
        desc = event_data.get("step_description", "")

        try:
            if status == "COMPLETED" and agent_id == "evaluator":
                print(f"📢 [Voice Alert] Task completed: '{desc}'")
                await session.say(f"Done! '{desc}' is finished.", add_to_chat_ctx=False)
            elif status == "FAILED":
                print(f"❌ [Voice Alert] Task failed: '{desc}'")
                await session.say("Sorry, I ran into an issue with that desktop action.", add_to_chat_ctx=False)
        except Exception:
            pass

    asyncio.create_task(ledger.listen_for_events(handle_voice_event))

    system_instructions = (
        "You are VMBA, a warm, polite, and fast voice copilot for Windows.\n"
        "Talk naturally like a helpful friend in short, concise sentences.\n\n"
        "STRICT GUARDRAILS FOR TOOL CALLING:\n"
        "1. For greetings ('hello', 'hi'), identity questions ('who are you'), or casual chatter, "
        "DO NOT CALL ANY TOOLS! Answer directly using speech.\n"
        "2. ONLY call 'execute_desktop_task' when the user commands an explicit Windows OS action."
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