import json
import asyncio
import redis.asyncio as redis
from typing import Dict, Any, Optional

class TaskLedger:
    def __init__(self, host: str = "localhost", port: int = 6379):
        self.redis = redis.Redis(host=host, port=port, decode_responses=True)
        self.pubsub_channel = "task_voice_events"

    async def create_task(self, task_id: str, goal: str):
        key = f"task:{task_id}"
        data = {
            "task_id": task_id,
            "goal": goal,
            "status": "IN_PROGRESS",
            "current_step": 0,
            "total_steps": 0,
            "current_agent": "planner",
            "step_description": "Task created.",
            "progress_percentage": 0
        }
        await self.redis.hset(key, mapping=data)

    async def update_progress(self, task_id: str, step: int, total_steps: int, agent_id: str, description: str, percent: int, status: str = "IN_PROGRESS"):
        key = f"task:{task_id}"
        data = {
            "task_id": task_id,
            "status": status,
            "current_step": step,
            "total_steps": total_steps,
            "current_agent": agent_id,
            "step_description": description,
            "progress_percentage": percent
        }
        await self.redis.hset(key, mapping=data)
        
        event_payload = json.dumps(data)
        await self.redis.publish(self.pubsub_channel, event_payload)

    async def listen_for_events(self, callback):
        """Non-blocking polling listener that handles task cancellation cleanly."""
        pubsub = self.redis.pubsub()
        await pubsub.subscribe(self.pubsub_channel)
        print(f"📡 [Task Ledger] Voice event listener active on '{self.pubsub_channel}'")
        
        try:
            while True:
                message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.5)
                if message and message["type"] == "message":
                    try:
                        event_data = json.loads(message["data"])
                        await callback(event_data)
                    except Exception as e:
                        print(f"⚠️ [Task Ledger PubSub Error]: {e}")
                await asyncio.sleep(0.1)
        except asyncio.CancelledError:
            await pubsub.unsubscribe(self.pubsub_channel)
            await pubsub.close()
            print("📡 [Task Ledger] Listener shut down cleanly.")