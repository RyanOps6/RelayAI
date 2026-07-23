import asyncio
import traceback
from typing import TypedDict, Dict, Any, List
from langgraph.graph import StateGraph, END
from planner import Planner
from base_agent import AgentRegistry
from redis_task_ledger import TaskLedger

class OrchestratorState(TypedDict):
    task_id: str
    goal: str
    plan: Dict[str, Any]
    current_step_index: int
    action_history: List[Dict[str, Any]]
    context_variables: Dict[str, Any]
    status: str
    error_message: str

planner_instance = Planner()
ledger_instance = TaskLedger()

async def planner_node(state: OrchestratorState) -> Dict[str, Any]:
    print(f"\n🧠 [Orchestrator] Planning task #{state['task_id']}: '{state['goal']}'")
    await ledger_instance.create_task(state["task_id"], state["goal"])

    try:
        execution_plan = await asyncio.wait_for(
            planner_instance.generate_plan(state["goal"]), 
            timeout=20.0
        )
        plan_dict = execution_plan.model_dump()
        
        if not plan_dict.get("steps"):
            raise ValueError("Planner returned an empty list of steps.")

        await ledger_instance.update_progress(
            task_id=state["task_id"],
            step=0,
            total_steps=execution_plan.total_steps or len(execution_plan.steps),
            agent_id="planner",
            description=state["goal"],
            percent=10
        )
        return {"plan": plan_dict, "status": "IN_PROGRESS"}
    except Exception as e:
        print(f"❌ [Planner Failure Details]: {e}")
        traceback.print_exc()
        await ledger_instance.update_progress(
            task_id=state["task_id"],
            step=0,
            total_steps=0,
            agent_id="planner",
            description=state["goal"],
            percent=0,
            status="FAILED"
        )
        return {"status": "FAILED", "error_message": str(e)}


async def dispatcher_node(state: OrchestratorState) -> Dict[str, Any]:
    if state.get("status") == "FAILED":
        return {"status": "FAILED"}

    plan = state.get("plan", {})
    step_idx = state.get("current_step_index", 0)
    steps = plan.get("steps", [])
    
    if not steps or step_idx >= len(steps):
        return {"status": "COMPLETED"}

    current_step = steps[step_idx]
    agent_id = current_step.get("agent_id", "os_controller")
    description = current_step.get("description") or f"Executing step {step_idx + 1}"
    
    percent = int(((step_idx + 1) / len(steps)) * 90) + 10
    print(f"⚙️ [Dispatcher] Step {step_idx + 1}/{len(steps)}: Running '{agent_id}' -> {description}")

    try:
        worker = AgentRegistry.get_agent(agent_id)
        
        params = dict(current_step.get("parameters", {}))
        if "action_name" in current_step and "action_name" not in params:
            params["action_name"] = current_step["action_name"]
            
        validated_params = worker.pydantic_schema(**params)
        result = await worker.execute(state, validated_params)
        
        if isinstance(result, dict) and result.get("status") == "FAILED":
            err_msg = result.get("error") or result.get("message") or "Worker execution failed"
            print(f"❌ [Dispatcher Error]: {err_msg}")
            await ledger_instance.update_progress(
                task_id=state["task_id"],
                step=step_idx + 1,
                total_steps=len(steps),
                agent_id=agent_id,
                description=state["goal"],
                percent=0,
                status="FAILED"
            )
            return {"status": "FAILED", "error_message": err_msg}

        history = list(state.get("action_history", []))
        history.append({"step": current_step, "result": result})
        
        return {
            "current_step_index": step_idx + 1,
            "action_history": history,
            "status": "IN_PROGRESS"
        }
    except Exception as e:
        print(f"❌ [Dispatcher Exception]: {e}")
        await ledger_instance.update_progress(
            task_id=state["task_id"],
            step=step_idx + 1,
            total_steps=len(steps),
            agent_id=agent_id,
            description=state["goal"],
            percent=0,
            status="FAILED"
        )
        return {"status": "FAILED", "error_message": str(e)}


async def evaluator_node(state: OrchestratorState) -> Dict[str, Any]:
    if state.get("status") == "FAILED":
        return {"status": "FAILED"}
    
    plan = state.get("plan", {})
    steps = plan.get("steps", [])
    
    # Never mark as COMPLETED if steps list is empty or execution hasn't finished all steps
    if not steps or state["current_step_index"] < len(steps):
        return {"status": "FAILED"}

    print(f"🎉 [Orchestrator] Task #{state['task_id']} COMPLETED successfully!")
    await ledger_instance.update_progress(
        task_id=state["task_id"],
        step=len(steps),
        total_steps=len(steps),
        agent_id="evaluator",
        description=state["goal"],
        percent=100,
        status="COMPLETED"
    )
    return {"status": "COMPLETED"}


# Conditional Routing Functions
def route_after_planner(state: OrchestratorState) -> str:
    if state.get("status") == "FAILED":
        return END
    return "dispatcher"

def route_next(state: OrchestratorState) -> str:
    if state.get("status") in ["COMPLETED", "FAILED"]:
        return END
    return "dispatcher"


builder = StateGraph(OrchestratorState)
builder.add_node("planner", planner_node)
builder.add_node("dispatcher", dispatcher_node)
builder.add_node("evaluator", evaluator_node)

builder.set_entry_point("planner")

# Conditional edge prevents dispatcher from running on planner failures!
builder.add_conditional_edges("planner", route_after_planner)
builder.add_edge("dispatcher", "evaluator")
builder.add_conditional_edges("evaluator", route_next)

graph_orchestrator = builder.compile()


async def run_orchestrator_task(task_id: str, user_goal: str):
    initial_state: OrchestratorState = {
        "task_id": task_id,
        "goal": user_goal,
        "plan": {},
        "current_step_index": 0,
        "action_history": [],
        "context_variables": {},
        "status": "PENDING",
        "error_message": ""
    }
    await graph_orchestrator.ainvoke(initial_state)