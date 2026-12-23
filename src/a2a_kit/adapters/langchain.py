"""Adapter: serve any LangChain Runnable (chain, agent, LCEL pipeline) over A2A.

    # my_pkg/chain.py
    from a2a_kit.adapters.langchain import LangChainLogic
    logic = LangChainLogic(my_runnable, input_key="question")   # dict-input chains
    logic = LangChainLogic(my_runnable)                         # chains that take a plain string

    # agent.yaml  ->  logic: {use: my_pkg.chain:logic}

Tool calls made inside the chain/agent are streamed to the caller as Progress updates.
The chain's final output (str, AIMessage, or dict) becomes the A2A Artifact.
"""
from __future__ import annotations

from typing import Any, AsyncIterator

from a2a_kit.contracts import Failed, Final, Progress, TaskInput, Update


def extract_text(out: Any, output_key: str | None = None) -> Any:
    """Turn the many shapes LangChain returns into a str (or leave dict/list as data)."""
    if output_key and isinstance(out, dict) and output_key in out:
        out = out[output_key]
    if isinstance(out, str):
        return out
    content = getattr(out, "content", None)          # AIMessage / BaseMessage
    if content is not None:
        return content if isinstance(content, str) else "".join(
            p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
    if isinstance(out, dict):
        if "output" in out:                           # classic AgentExecutor
            return extract_text(out["output"])
        if "messages" in out and out["messages"]:     # LangGraph-style agents
            return extract_text(out["messages"][-1])
    return out


class LangChainLogic:
    def __init__(self, runnable: Any, input_key: str | None = None,
                 output_key: str | None = None, show_tools: bool = True, build_input=None):
        """
        runnable:    any LangChain Runnable (has .ainvoke / .astream_events)
        input_key:   if set, input is {input_key: text}; otherwise the plain text string
        output_key:  pick this key from dict outputs
        show_tools:  stream "Using tool: x" Progress updates
        build_input: optional fn(TaskInput) -> input, for full control (e.g. chat history)
        """
        self.runnable, self.input_key, self.output_key = runnable, input_key, output_key
        self.show_tools, self.build_input = show_tools, build_input

    def _input(self, task: TaskInput) -> Any:
        if self.build_input:
            return self.build_input(task)
        return {self.input_key: task.text} if self.input_key else task.text

    async def handle(self, task: TaskInput) -> AsyncIterator[Update]:
        result: Any = None
        got = False
        async for ev in self.runnable.astream_events(self._input(task), version="v2"):
            kind = ev["event"]
            if kind == "on_tool_start" and self.show_tools:
                yield Progress(f"Using tool: {ev['name']}")
            elif kind == "on_chain_end" and not ev.get("parent_ids"):   # the outermost run
                result, got = ev["data"].get("output"), True
        if not got:
            yield Failed("The LangChain runnable finished without producing output.")
            return
        out = extract_text(result, self.output_key)
        yield Final(text=out) if isinstance(out, str) else Final(data=out)
