"""Talk to ANY A2A agent by URL. Hides cards, tasks and streaming behind ask()/stream()."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Awaitable, Callable

import httpx

from a2a.client import ClientConfig, create_client
from a2a.helpers import get_artifact_text, get_data_parts, get_message_text, new_text_message
from a2a.types.a2a_pb2 import AgentCard, CancelTaskRequest, GetTaskRequest, Role, SendMessageRequest, TaskState

_STATE = {
    TaskState.TASK_STATE_SUBMITTED: "submitted",
    TaskState.TASK_STATE_WORKING: "working",
    TaskState.TASK_STATE_COMPLETED: "completed",
    TaskState.TASK_STATE_FAILED: "failed",
    TaskState.TASK_STATE_CANCELED: "canceled",
    TaskState.TASK_STATE_REJECTED: "rejected",
    TaskState.TASK_STATE_INPUT_REQUIRED: "input_required",
    TaskState.TASK_STATE_AUTH_REQUIRED: "auth_required",
}
_FINAL = {"completed", "failed", "canceled", "rejected"}
_STOP = _FINAL | {"input_required", "auth_required"}


class RemoteAgentError(RuntimeError):
    pass


@dataclass
class AgentEvent:
    """One simple event from a remote agent (a friendly view of an A2A stream item)."""
    state: str                 # working / completed / input_required / failed ...
    text: str = ""
    data: list[Any] = field(default_factory=list)
    kind: str = "status"       # "status" or "artifact"
    task_id: str = ""
    context_id: str = ""


@dataclass
class Reply:
    """Final outcome of ask()."""
    state: str
    text: str
    data: list[Any]
    task_id: str
    context_id: str
    progress: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.state == "completed"

    @property
    def needs_input(self) -> bool:
        return self.state == "input_required"


class RemoteAgent:
    def __init__(self, url: str, api_key: str | None = None, header: str = "X-API-Key",
                 timeout: float = 60.0):
        self.url = url.rstrip("/")
        headers = {header: api_key} if api_key else {}
        self._http = httpx.AsyncClient(headers=headers, timeout=timeout)
        self._client = None
        self.card: AgentCard | None = None

    async def connect(self) -> "RemoteAgent":
        if self._client is None:
            try:
                self._client = await create_client(self.url, ClientConfig(httpx_client=self._http, streaming=True))
            except Exception as exc:
                raise RemoteAgentError(f"Cannot reach agent at {self.url}: {exc}") from exc
            # the factory already resolved the card internally; read it again for display/tooling
            from a2a.client import A2ACardResolver
            self.card = await A2ACardResolver(self._http, self.url).get_agent_card()
        return self

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()
        await self._http.aclose()

    async def __aenter__(self):
        return await self.connect()

    async def __aexit__(self, *exc):
        await self.close()

    # -- calling ------------------------------------------------------------
    async def stream(self, text: str, context_id: str | None = None,
                     task_id: str | None = None) -> AsyncIterator[AgentEvent]:
        await self.connect()
        msg = new_text_message(text, role=Role.ROLE_USER, context_id=context_id, task_id=task_id)
        msg.message_id = str(uuid.uuid4())
        try:
            async for resp in self._client.send_message(SendMessageRequest(message=msg)):
                which = resp.WhichOneof("payload")
                if which == "status_update":
                    u = resp.status_update
                    yield AgentEvent(_STATE.get(u.status.state, "unknown"),
                                     get_message_text(u.status.message) if u.status.HasField("message") else "",
                                     [], "status", u.task_id, u.context_id)
                elif which == "artifact_update":
                    u = resp.artifact_update
                    yield AgentEvent("working", get_artifact_text(u.artifact), get_data_parts(u.artifact.parts),
                                     "artifact", u.task_id, u.context_id)
                elif which == "task":
                    t = resp.task
                    text_out = "\n".join(x for x in (get_artifact_text(a) for a in t.artifacts) if x)
                    data = [d for a in t.artifacts for d in get_data_parts(a.parts)]
                    if not text_out and t.status.HasField("message"):
                        text_out = get_message_text(t.status.message)
                    yield AgentEvent(_STATE.get(t.status.state, "unknown"), text_out, data, "status", t.id, t.context_id)
                elif which == "message":
                    m = resp.message
                    yield AgentEvent("completed", get_message_text(m), get_data_parts(m.parts), "status", m.task_id, m.context_id)
        except Exception as exc:
            raise RemoteAgentError(f"Call to {self.url} failed: {exc}") from exc

    async def ask(self, text: str, context_id: str | None = None, task_id: str | None = None,
                  on_progress: Callable[[str], Any] | None = None) -> Reply:
        """Send text, wait for the agent to finish (or ask a question), return a Reply."""
        state, answer, data, tid, cid, progress = "unknown", "", [], task_id or "", context_id or "", []
        async for ev in self.stream(text, context_id, task_id):
            tid, cid = ev.task_id or tid, ev.context_id or cid
            state = ev.state if ev.kind == "status" else state
            if ev.kind == "artifact":
                answer = ev.text or answer
                data += ev.data
            elif ev.state == "working" and ev.text:
                progress.append(ev.text)
                if on_progress:
                    r = on_progress(ev.text)
                    if hasattr(r, "__await__"):
                        await r
            elif ev.state in _STOP:
                answer = ev.text or answer
                data = ev.data or data
        return Reply(state, answer, data, tid, cid, progress)

    async def get_task(self, task_id: str) -> Reply:
        """Look up a task's current state later (useful for long-running work)."""
        await self.connect()
        return self._task_to_reply(await self._client.get_task(GetTaskRequest(id=task_id)))

    async def cancel(self, task_id: str) -> Reply:
        """Ask the agent to stop a running task."""
        await self.connect()
        try:
            return self._task_to_reply(await self._client.cancel_task(CancelTaskRequest(id=task_id)))
        except Exception as exc:
            raise RemoteAgentError(f"Cancel failed: {exc}") from exc

    @staticmethod
    def _task_to_reply(t) -> Reply:
        text = "\n".join(x for x in (get_artifact_text(a) for a in t.artifacts) if x)
        if not text and t.status.HasField("message"):
            text = get_message_text(t.status.message)
        return Reply(_STATE.get(t.status.state, "unknown"), text,
                     [d for a in t.artifacts for d in get_data_parts(a.parts)], t.id, t.context_id)

    # -- use another agent as a tool inside LangGraph/LangChain/ADK/etc -------------
    def as_tool(self) -> Callable[[str], Awaitable[str]]:
        """Return a plain async function(text)->str; wrap it with your framework's tool decorator."""
        async def call_agent(text: str) -> str:
            r = await self.ask(text)
            return r.text if r.state in ("completed", "input_required") else f"[{r.state}] {r.text}"
        call_agent.__name__ = (self.card.name if self.card else "remote_agent").lower().replace(" ", "_")
        call_agent.__doc__ = self.card.description if self.card else f"Remote A2A agent at {self.url}"
        return call_agent
