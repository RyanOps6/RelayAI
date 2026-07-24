from abc import ABC, abstractmethod
from typing import Dict, Any, Type, Literal, Optional
from pydantic import BaseModel


class BaseAgent(ABC):
    agent_id: str
    description: str
    pydantic_schema: Optional[Type[BaseModel]] = None
    risk_level: Literal["LOW", "MEDIUM", "HIGH_HITL"] = "LOW"

    @abstractmethod
    async def execute(self, state: Dict[str, Any] = None, action_params: Any = None, **kwargs) -> Dict[str, Any]:
        """Executes the specific worker task and returns result data."""
        pass


class AgentRegistry:
    _registry: Dict[str, BaseAgent] = {}

    @classmethod
    def register(cls, agent: BaseAgent):
        if hasattr(agent, "agent_id") and agent.agent_id:
            cls._registry[agent.agent_id] = agent
            print(f"🔌 [Agent Registry] Successfully registered worker: '{agent.agent_id}'")

    @classmethod
    def register_worker(cls, agent: BaseAgent):
        cls.register(agent)

    @classmethod
    def register_agent(cls, agent: BaseAgent):
        cls.register(agent)

    @classmethod
    def get_agent(cls, agent_id: str) -> BaseAgent:
        if agent_id not in cls._registry:
            raise KeyError(f"Worker '{agent_id}' is not registered in AgentRegistry.")
        return cls._registry[agent_id]

    @classmethod
    def list_agents_info(cls) -> str:
        info = []
        for aid, agent in cls._registry.items():
            desc = getattr(agent, "description", "No description provided.")
            info.append(f"- Agent ID: '{aid}' | Description: {desc}")
        return "\n".join(info)