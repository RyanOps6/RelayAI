from abc import ABC, abstractmethod
from typing import Dict, Any, Type, Literal
from pydantic import BaseModel

class BaseAgent(ABC):
    agent_id: str
    description: str
    pydantic_schema: Type[BaseModel]
    risk_level: Literal["LOW", "MEDIUM", "HIGH_HITL"] = "LOW"

    @abstractmethod
    async def execute(self, state: Dict[str, Any], action_params: BaseModel) -> Dict[str, Any]:
        """Executes the specific worker task and returns result data."""
        pass

class AgentRegistry:
    _registry: Dict[str, BaseAgent] = {}

    @classmethod
    def register(cls, agent: BaseAgent):
        cls._registry[agent.agent_id] = agent
        print(f"🔌 [Agent Registry] Successfully registered worker: '{agent.agent_id}'")

    @classmethod
    def get_agent(cls, agent_id: str) -> BaseAgent:
        if agent_id not in cls._registry:
            raise KeyError(f"Worker '{agent_id}' is not registered in AgentRegistry.")
        return cls._registry[agent_id]

    @classmethod
    def list_agents_info(cls) -> str:
        """Returns description and parameter schemas of all registered tools for the Planner LLM."""
        info = []
        for aid, agent in cls._registry.items():
            schema_json = agent.pydantic_schema.model_json_schema()
            props = schema_json.get("properties", {})
            param_desc = ", ".join([f"'{k}': {v.get('description', '')}" for k, v in props.items()])
            info.append(f"- Agent ID: '{aid}': {agent.description}\n  Allowed Parameters: {{{param_desc}}}")
        return "\n".join(info)