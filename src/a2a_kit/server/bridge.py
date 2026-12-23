"""Bridge: translates between the A2A SDK's executor events and our AgentLogic."""
from __future__ import annotations

import json
import logging

from a2a.helpers import get_artifact_text, get_data_parts, get_message_text, new_task_from_user_message, new_text_message, new_text_part, new_data_part
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.tasks import TaskStore, TaskUpdater
from a2a.types.a2a_pb2 import ListTasksRequest, Role, Task, TaskState

from a2a_kit.contracts import AgentLogic, Failed, Final, NeedInput, Progress, TaskInput, Turn
from a2a_kit.errors import public_error

log = logging.getLogger("a2a_kit.server")


_PROGRESS = "a2a_kit_progress"   # message metadata key: a status note, not part of the conversation
_UNFINISHED = {TaskState.TASK_STATE_SUBMITTED, TaskState.TASK_STATE_WORKING}


def _earlier_task_turns(task: Task) -> list[Turn]:
    """One earlier task as conversation turns: what was asked, then what was answered.
    Progress notes and error messages are left out."""
    turns = [
        Turn("user" if m.role == Role.ROLE_USER else "agent", get_message_text(m))
        for m in task.history
        if get_message_text(m) and _PROGRESS not in m.metadata
    ]
    if task.status.state == TaskState.TASK_STATE_INPUT_REQUIRED and get_message_text(task.status.message):
        turns.append(Turn("agent", get_message_text(task.status.message)))
    for artifact in task.artifacts:
        text = get_artifact_text(artifact) or "\n".join(json.dumps(d) for d in get_data_parts(artifact.parts))
        if text:
            turns.append(Turn("agent", text))
    return turns


class LogicExecutor(AgentExecutor):
    """Runs any AgentLogic as an A2A agent."""

    def __init__(self, logic: AgentLogic, task_store: TaskStore | None = None, history_tasks: int = 0):
        self.logic = logic
        self.task_store = task_store
        self.history_tasks = history_tasks

    async def _earlier_turns(self, context: RequestContext, task: Task) -> list[Turn]:
        """Turns from earlier tasks with the same context_id, oldest first."""
        if self.task_store is None or not self.history_tasks:
            return []
        found = await self.task_store.list(     # newest first; +1 because it may include this task
            ListTasksRequest(context_id=task.context_id, page_size=self.history_tasks + 1), context.call_context)
        earlier = [t for t in found.tasks if t.id != task.id][:self.history_tasks]
        return [turn for t in reversed(earlier) if t.status.state not in _UNFINISHED
                for turn in _earlier_task_turns(t)]

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        message = context.message
        task = context.current_task
        if task is None:                      # first message of a new task
            task = new_task_from_user_message(message)
            await event_queue.enqueue_event(task)
        updater = TaskUpdater(event_queue, task.id, task.context_id)

        try:
            history = await self._earlier_turns(context, task)
            history += [
                Turn("user" if m.role == Role.ROLE_USER else "agent", get_message_text(m))
                for m in task.history
                if m.message_id != message.message_id and get_message_text(m)
            ]
            # The agent's last question (INPUT_REQUIRED) lives in the task status, not in history.
            if (task.status.state == TaskState.TASK_STATE_INPUT_REQUIRED
                    and task.status.HasField("message") and get_message_text(task.status.message)):
                history.append(Turn("agent", get_message_text(task.status.message)))
            inp = TaskInput(text=context.get_user_input(), context_id=task.context_id,
                            task_id=task.id, history=history,
                            metadata=dict(context.metadata or {}))
            await updater.start_work()
            log.info("task %s started: %r", task.id, inp.text[:80])

            async for upd in self.logic.handle(inp):
                if isinstance(upd, Progress):
                    await updater.update_status(TaskState.TASK_STATE_WORKING, updater.new_agent_message([new_text_part(upd.text)], metadata={_PROGRESS: True}))
                elif isinstance(upd, NeedInput):
                    await updater.requires_input(updater.new_agent_message([new_text_part(upd.text)]))
                    return
                elif isinstance(upd, Failed):
                    await updater.failed(updater.new_agent_message([new_text_part(upd.text)]))
                    return
                elif isinstance(upd, Final):
                    parts = []
                    if upd.text:
                        parts.append(new_text_part(upd.text))
                    if upd.data is not None:
                        parts.append(new_data_part(upd.data))
                    await updater.add_artifact(parts=parts or [new_text_part("")], name=upd.name)
                    await updater.complete()
                    return
            # logic finished without a Final/NeedInput/Failed
            await updater.failed(updater.new_agent_message([new_text_part("Agent produced no result.")]))
        except Exception as exc:  # full details go to the server log only, never to the caller
            log.exception("task %s crashed", task.id)
            await updater.failed(updater.new_agent_message([new_text_part(f"Agent error: {public_error(exc)}")]))

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        tid = context.task_id or ""
        cid = context.context_id or ""
        await TaskUpdater(event_queue, tid, cid).cancel()
