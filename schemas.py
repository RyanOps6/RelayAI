from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field

class Step(BaseModel):
    step_id: Optional[str] = Field(default="step_1", description="Unique identifier for step")
    step_number: Optional[int] = Field(default=1, description="Step order index")
    agent_id: str = Field(default="os_controller", description="ID of worker agent")
    action_name: str = Field(description="Action to perform e.g. launch_app, type_text, close_app")
    description: Optional[str] = Field(default="", description="Human-readable description of step")
    parameters: Dict[str, Any] = Field(default_factory=dict, description="Execution parameters for worker")

class ExecutionPlan(BaseModel):
    goal: str = Field(description="The original user goal")
    steps: List[Step] = Field(default_factory=list, description="Steps to complete the task")
    total_steps: Optional[int] = Field(default=1, description="Total count of execution steps")