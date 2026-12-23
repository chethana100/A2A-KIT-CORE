"""Adapter: serve a compiled LangGraph graph over A2A.

    # my_pkg/graph.py
    from a2a_kit.adapters.langgraph import LangGraphLogic
    logic = LangGraphLogic(compiled_graph, input_key="question", output_key="answer")

    # agent.yaml  ->  logic: {use: my_pkg.graph:logic}

Each finished graph node is streamed to the caller as a Progress update. The value
found under `output_key` in the final state becomes the A2A Artifact.

Optional extras (all backward compatible):
  data_key   state key holding JSON-friendly data, sent alongside the text answer
             (e.g. per-agent results that a dashboard can read).
  error_key  state key; if non-empty at the end, the task FAILS with that text
             instead of completing.
"""
from __future__ import annotations

from typing import Any, AsyncIterator

from a2a_kit.contracts import Failed, Final, NeedInput, Progress, TaskInput, Update


def as_text(value: Any) -> Any:
    """Some chat models can return a list of content blocks instead of a string.
    Turn that into plain text; leave anything else untouched."""
    if isinstance(value, list) and value and all(
        isinstance(p, str) or (isinstance(p, dict) and p.get("type", "text") == "text" and "text" in p)
        for p in value
    ):
        return "".join(p if isinstance(p, str) else p["text"] for p in value)
    return value


class LangGraphLogic:
    def __init__(self, graph: Any, input_key: str = "input", output_key: str = "output",
                 question_key: str | None = None, show_nodes: bool = True,
                 build_input=None, data_key: str | None = None, error_key: str | None = None):
        """
        graph:        a compiled LangGraph graph (anything with .astream)
        input_key:    state key that receives the user's text
        output_key:   state key holding the final answer
        question_key: optional state key; if set and non-empty the agent asks the caller that question
        build_input:  optional fn(TaskInput)->dict for full control over the initial state
        data_key:     optional state key whose value is returned as structured data
        error_key:    optional state key; non-empty means the task failed (value = message)
        """
        self.graph, self.input_key, self.output_key = graph, input_key, output_key
        self.question_key, self.show_nodes, self.build_input = question_key, show_nodes, build_input
        self.data_key, self.error_key = data_key, error_key

    async def handle(self, task: TaskInput) -> AsyncIterator[Update]:
        state_in = self.build_input(task) if self.build_input else {self.input_key: task.text}
        final_state: dict[str, Any] = dict(state_in)
        async for chunk in self.graph.astream(state_in, stream_mode="updates"):
            for node, delta in chunk.items():
                if isinstance(delta, dict):
                    final_state.update(delta)
                if self.show_nodes:
                    yield Progress(f"Step finished: {node}")
        if self.error_key and final_state.get(self.error_key):
            yield Failed(str(final_state[self.error_key]))
            return
        if self.question_key and final_state.get(self.question_key):
            yield NeedInput(str(final_state[self.question_key]))
            return
        if self.output_key not in final_state:
            yield Failed(f"Graph finished without setting '{self.output_key}'.")
            return
        out = as_text(final_state[self.output_key])
        data = final_state.get(self.data_key) if self.data_key else None
        if isinstance(out, str):
            yield Final(text=out, data=data)
        else:
            yield Final(data=out if data is None else data)
