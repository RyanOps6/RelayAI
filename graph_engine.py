import asyncio
from base_agent import AgentRegistry
from planner import Planner
from redis_task_ledger import TaskLedger


async def planner_node(state: dict) -> dict:
    goal = state.get("goal", "")
    planner = Planner()
    plan = await planner.generate_plan(goal)
    state["plan"] = plan
    return state


async def dispatcher_node(state: dict) -> dict:
    plan = state.get("plan")
    steps = plan.steps if plan else []

    for step in steps:
        if hasattr(step, "model_dump"):
            step_dict = step.model_dump()
        elif hasattr(step, "dict"):
            step_dict = step.dict()
        elif isinstance(step, dict):
            step_dict = step
        else:
            step_dict = vars(step)

        agent_id = step_dict.get("agent_id", "os_controller")
        action_name = step_dict.get("action_name", "auto")
        parameters = step_dict.get("parameters", {})

        worker = AgentRegistry.get_agent(agent_id)
        if not worker:
            raise RuntimeError(f"Worker '{agent_id}' is not registered in AgentRegistry.")

        total_steps = getattr(plan, "total_steps", len(steps))
        step_num = step_dict.get("step_number", 1)
        print(f"⚙️ [Dispatcher] Step {step_num}/{total_steps}: Running '{agent_id}' -> Execute '{action_name}'")

        action_fn = getattr(worker, action_name, None)

        if callable(action_fn):
            if asyncio.iscoroutinefunction(action_fn):
                result = await action_fn(parameters)
            else:
                result = action_fn(parameters)
        elif hasattr(worker, "execute") and callable(getattr(worker, "execute")):
            exec_fn = getattr(worker, "execute")
            if asyncio.iscoroutinefunction(exec_fn):
                result = await exec_fn(state=state, action_params=parameters, action_name=action_name)
            else:
                result = exec_fn(state=state, action_params=parameters, action_name=action_name)
        elif hasattr(worker, "execute_action") and callable(getattr(worker, "execute_action")):
            result = worker.execute_action(action_name, parameters)
        else:
            raise RuntimeError(f"Worker '{agent_id}' has no callable method for action '{action_name}'.")

        if isinstance(result, dict) and result.get("status") == "FAILED":
            raise RuntimeError(f"Action '{action_name}' failed: {result.get('details')}")

    return state


async def evaluator_node(state: dict) -> dict:
    ledger = TaskLedger()
    task_id = state.get("task_id")
    goal = state.get("goal")

    print(f"🎉 [Orchestrator] Task #{task_id} COMPLETED successfully!")
    await ledger.publish_voice_event({
        "task_id": task_id,
        "status": "COMPLETED",
        "current_agent": "evaluator",
        "step_description": goal
    })
    return state


async def run_orchestrator_task(task_id: str, goal: str):
    ledger = TaskLedger()
    print(f"\n🧠 [Orchestrator] Planning task #{task_id}: '{goal}'")

    state = {"task_id": task_id, "goal": goal}

    try:
        state = await planner_node(state)
        state = await dispatcher_node(state)
        state = await evaluator_node(state)
    except Exception as err:
        print(f"❌ [Dispatcher Exception]: {err}")
        await ledger.publish_voice_event({
            "task_id": task_id,
            "status": "FAILED",
            "current_agent": "orchestrator",
            "step_description": goal
        })