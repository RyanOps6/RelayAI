import os
import sys
import asyncio
from dotenv import load_dotenv
from openai import AsyncOpenAI
from livekit import agents
from livekit.agents import AgentSession, Agent, JobContext, inference
from livekit.plugins import groq, silero, openai
from redis_task_ledger import TaskLedger

# Load environment variables
load_dotenv()

groq_key = os.getenv("GROQ_API_KEY")
nvidia_key = os.getenv("NVIDIA_API_KEY")

if not groq_key or "your_" in groq_key:
    print("❌ ERROR: GROQ_API_KEY is missing or invalid in .env!")
    sys.exit(1)

if not nvidia_key or "your_" in nvidia_key:
    print("❌ ERROR: NVIDIA_API_KEY is missing or invalid in .env!")
    sys.exit(1)

async def entrypoint(ctx: JobContext):
    print(f"🎙️ [VMBA Gateway] Connecting to LiveKit Room: {ctx.room.name}...")
    await ctx.connect()
    print("✅ [VMBA Gateway] Connected successfully. Initializing Voice & State Ledger...")

    # 1. Initialize Task Ledger Client
    ledger = TaskLedger()

    # 2. Configure Async Client specifically for NVIDIA NIM REST Endpoint
    nvidia_client = AsyncOpenAI(
        base_url="https://integrate.api.nvidia.com/v1",
        api_key=nvidia_key,
    )

    # 3. Configure Providers
    stt_provider = groq.STT(model="whisper-large-v3-turbo", api_key=groq_key)
    llm_provider = openai.LLM(
        client=nvidia_client,
        model="meta/llama-3.1-8b-instruct",
        temperature=0.6,
    )
    tts_provider = inference.TTS("cartesia/sonic-3")
    vad_provider = silero.VAD.load()

    # 4. Create Agent Session
    session = AgentSession(
        stt=stt_provider,
        llm=llm_provider,
        tts=tts_provider,
        vad=vad_provider,
    )

    # 5. Define Voice Alert Handler for Background Redis Events
    async def handle_voice_event(event_data: dict):
        desc = event_data.get("step_description", "")
        status = event_data.get("status", "")
        percent = event_data.get("progress_percentage", 0)

        if status == "COMPLETED" or percent == 100:
            print(f"📢 [Voice Alert] Task completed: {desc}")
            await session.generate_reply(
                instructions=f"Announce to the user in one short sentence: 'Task complete: {desc}'"
            )
        elif percent in [25, 50, 75]:
            print(f"📢 [Voice Alert] Progress milestone ({percent}%): {desc}")
            await session.generate_reply(
                instructions=f"Briefly tell the user: 'Update: {desc}'"
            )

    # 6. Start Background Event Listener Loop
    asyncio.create_task(ledger.listen_for_events(handle_voice_event))

    # 7. Start Agent Session
    system_instructions = (
        "You are VMBA (Voice Main Brain Agent), a real-time conversational AI assistant. "
        "Your voice is natural, friendly, and concise. "
        "Always respond in 1 or 2 short, clear sentences."
    )

    await session.start(
        room=ctx.room,
        agent=Agent(instructions=system_instructions),
    )

    await session.generate_reply(
        instructions="Greet the user politely in one brief sentence and tell them you are online and listening."
    )

if __name__ == "__main__":
    agents.cli.run_app(agents.WorkerOptions(entrypoint_fnc=entrypoint))