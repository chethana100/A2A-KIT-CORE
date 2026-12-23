"""Bridge: translates between the A2A SDK's executor events and our AgentLogic."""
from __future__ import annotations

import logging

from a2a.helpers import get_message_text, new_task_from_user_message, new_text_message, new_text_part, new_data_part
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.tasks import TaskUpdater
from a2a.types.a2a_pb2 import Role, TaskState

from a2a_kit.contracts import AgentLogic, Failed, Final, NeedInput, Progress, TaskInput, Turn
from a2a_kit.errors import public_error

log = logging.getLogger("a2a_kit.server")


class LogicExecutor(AgentExecutor):
    """Runs any AgentLogic as an A2A agent."""

    def __init__(self, logic: AgentLogic):
        self.logic = logic

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        message = context.message
        task = context.current_task
        if task is None:                      # first message of a new task
            task = new_task_from_user_message(message)
            await event_queue.enqueue_event(task)
        updater = TaskUpdater(event_queue, task.id, task.context_id)

        history = [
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

        try:
            async for upd in self.logic.handle(inp):
                if isinstance(upd, Progress):
                    await updater.update_status(TaskState.TASK_STATE_WORKING, updater.new_agent_message([new_text_part(upd.text)]))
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
