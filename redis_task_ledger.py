import os
import json
import redis.asyncio as redis
from dotenv import load_dotenv

load_dotenv()


class TaskLedger:
    def __init__(self):
        redis_host = os.getenv("REDIS_HOST", "localhost")
        redis_port = int(os.getenv("REDIS_PORT", 6379))
        self.redis = redis.Redis(host=redis_host, port=redis_port, decode_responses=True)

    async def publish_voice_event(self, event_data: dict):
        """Publishes task completion/failure events to the Redis voice channel."""
        try:
            payload = json.dumps(event_data)
            await self.redis.publish("task_voice_events", payload)
        except Exception as err:
            print(f"⚠️ [TaskLedger] Failed to publish voice event: {err}")

    async def listen_for_events(self, callback):
        """Subscribes to Redis voice events and passes them to the Gateway handler."""
        pubsub = self.redis.pubsub()
        await pubsub.subscribe("task_voice_events")
        print("📡 [Task Ledger] Voice event listener active on 'task_voice_events'")

        async for message in pubsub.listen():
            if message and message.get("type") == "message":
                try:
                    data = json.loads(message.get("data", "{}"))
                    await callback(data)
                except Exception as err:
                    print(f"⚠️ [TaskLedger Event Error]: {err}")