import os
import json
import time
import redis.asyncio as redis
from dotenv import load_dotenv

load_dotenv()

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")

class TaskLedger:
    def __init__(self):
        self.redis = redis.from_url(REDIS_URL, decode_responses=True)
        print(f"📊 [Redis Ledger] Initialized client connecting to: {REDIS_URL}")

    async def create_task(self, task_id: str, goal: str):
        """Initializes a new task state entry in Redis."""
        key = f"task:{task_id}"
        payload = {
            "task_id": task_id,
            "goal": goal,
            "status": "IN_PROGRESS",
            "current_step": 0,
            "total_steps": 1,
            "current_agent": "planner",
            "step_description": "Initializing execution plan...",
            "progress_percentage": 0,
            "created_at": time.time(),
            "last_updated": time.time()
        }
        await self.redis.hset(key, mapping=payload)
        print(f"📝 [Task Ledger] Created Task #{task_id}: '{goal}'")

    async def update_progress(self, task_id: str, step: int, total_steps: int, agent_id: str, description: str, percent: int, status: str = "IN_PROGRESS"):
        """Updates task state and publishes real-time event to VMBA voice subscriber."""
        key = f"task:{task_id}"
        payload = {
            "status": status,
            "current_step": step,
            "total_steps": total_steps,
            "current_agent": agent_id,
            "step_description": description,
            "progress_percentage": percent,
            "last_updated": time.time()
        }
        await self.redis.hset(key, mapping=payload)
        
        # Broadcast progress event for VMBA voice alerts
        event_data = {"task_id": task_id, "event": "PROGRESS_UPDATE", **payload}
        await self.redis.publish("task_voice_events", json.dumps(event_data))
        print(f"⚙️ [Task Ledger Update #{task_id}] {percent}% - {description}")

    async def get_task_status(self, task_id: str) -> dict:
        """Sub-millisecond query to check current task progress."""
        return await self.redis.hgetall(f"task:{task_id}")

    async def listen_for_events(self, callback_fn):
        """Background listener that triggers callback_fn when task events are emitted."""
        pubsub = self.redis.pubsub()
        await pubsub.subscribe("task_voice_events")
        print("📡 [Task Ledger] Voice event listener active on 'task_voice_events'")
        
        async for message in pubsub.listen():
            if message["type"] == "message":
                data = json.loads(message["data"])
                await callback_fn(data)