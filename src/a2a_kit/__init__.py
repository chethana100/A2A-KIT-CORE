"""a2a-kit: build once, plug in any agent, speak A2A v1.0."""
from a2a_kit.config import AgentConfig
from a2a_kit.contracts import AgentLogic, Failed, Final, NeedInput, Progress, TaskInput, Turn

__all__ = ["AgentConfig", "AgentLogic", "TaskInput", "Turn", "Progress", "NeedInput", "Final", "Failed"]
__version__ = "0.1.0"
