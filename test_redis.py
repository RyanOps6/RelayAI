import asyncio
from redis_task_ledger import TaskLedger

async def main():
    ledger = TaskLedger()
    await ledger.create_task("101", "Open Notepad and type Hello")
    await ledger.update_progress("101", 1, 2, "os_controller", "Opened Notepad window", 50)
    status = await ledger.get_task_status("101")
    print("🔍 Retrieved State from Redis:", status)
    await ledger.redis.aclose()

if __name__ == "__main__":
    asyncio.run(main())