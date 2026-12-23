"""Adapters turn framework-specific agents into an `AgentLogic`.

`custom` ships in the core. Framework adapters (langgraph, langchain, adk) are
optional extras and are added one at a time.
"""
from a2a_kit.adapters.custom import load_logic, to_logic

__all__ = ["load_logic", "to_logic"]
