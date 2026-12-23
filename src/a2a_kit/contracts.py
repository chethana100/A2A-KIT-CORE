"""Framework-free contract between YOUR agent logic and the A2A module.

Nothing in this file imports the A2A SDK or any agent framework. Your agent
only ever sees `TaskInput` and only ever produces `Update` objects.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Awaitable, Callable, Protocol, Union, runtime_checkable


@dataclass
class Turn:
    role: str  # "user" or "agent"
    text: str


@dataclass
class TaskInput:
    """What the agent receives for one incoming request."""
    text: str                                   # latest user message, as plain text
    context_id: str = ""                        # conversation id (same across turns)
    task_id: str = ""
    history: list[Turn] = field(default_factory=list)  # earlier turns of this conversation, oldest first
    metadata: dict[str, Any] = field(default_factory=dict)


# ---- What the agent can produce -------------------------------------------
@dataclass
class Progress:
    """A status note while still working (streamed to the caller)."""
    text: str


@dataclass
class NeedInput:
    """Ask the caller a question. Task pauses in INPUT_REQUIRED."""
    text: str


@dataclass
class Final:
    """The finished answer. Becomes an A2A Artifact; task goes COMPLETED."""
    text: str = ""
    data: Any = None            # optional JSON-serialisable structured result
    name: str = "result"


@dataclass
class Failed:
    """The agent could not do the job. Task goes FAILED."""
    text: str


Update = Union[Progress, NeedInput, Final, Failed]


@runtime_checkable
class AgentLogic(Protocol):
    """Anything with this method can be served over A2A."""

    def handle(self, task: TaskInput) -> AsyncIterator[Update]: ...


# What a user may hand us (see adapters/custom.py for how each is normalised)
LogicLike = Union[
    AgentLogic,
    Callable[[TaskInput], Awaitable[Union[str, Update]]],
    Callable[[TaskInput], AsyncIterator[Update]],
]
