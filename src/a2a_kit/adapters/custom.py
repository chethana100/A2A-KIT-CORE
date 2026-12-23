"""Adapter for plain Python: functions, async generators or AgentLogic objects."""
from __future__ import annotations

import asyncio
import importlib
import inspect
from typing import Any, AsyncIterator

from a2a_kit.contracts import AgentLogic, Failed, Final, Progress, NeedInput, TaskInput, Update

_UPDATES = (Progress, NeedInput, Final, Failed)


def _coerce(result: Any) -> Update:
    if isinstance(result, _UPDATES):
        return result
    if isinstance(result, str):
        return Final(text=result)
    if isinstance(result, (dict, list)):
        return Final(data=result)
    raise TypeError(f"Agent logic returned unsupported type: {type(result).__name__}")


def _is_async(fn: Any) -> bool:
    """True for async functions/generators, including objects with an async __call__."""
    call = getattr(fn, "__call__", None)
    return any(inspect.iscoroutinefunction(f) or inspect.isasyncgenfunction(f) for f in (fn, call))


class _FunctionLogic:
    def __init__(self, fn):
        self._fn = fn
        self._async = _is_async(fn)

    async def handle(self, task: TaskInput) -> AsyncIterator[Update]:
        # A plain function would block the event loop, and with it every other request,
        # so it runs in a worker thread. It must therefore be thread-safe.
        out = self._fn(task) if self._async else await asyncio.to_thread(self._fn, task)
        if inspect.isasyncgen(out):
            async for item in out:
                yield _coerce(item)
        else:
            if inspect.isawaitable(out):
                out = await out
            yield _coerce(out)


def to_logic(obj: Any) -> AgentLogic:
    """Normalise whatever the user supplied into an AgentLogic."""
    if hasattr(obj, "handle") and not inspect.isfunction(obj):
        return obj  # type: ignore[return-value]
    if callable(obj):
        return _FunctionLogic(obj)
    raise TypeError("logic must be a callable or an object with a .handle(task) method")


def load_logic(ref: str, options: dict | None = None) -> AgentLogic:
    """Load logic from a 'package.module:attribute' string (used by agent.yaml).

    If the attribute is a class it is instantiated with **options; if it is a
    factory/function returning logic it is NOT called -- use a class or an
    object. Plain async functions are supported directly.
    """
    module_name, _, attr = ref.partition(":")
    if not attr:
        raise ValueError(f"logic reference must look like 'module:attr', got {ref!r}")
    obj = getattr(importlib.import_module(module_name), attr)
    if inspect.isclass(obj):
        obj = obj(**(options or {}))
    return to_logic(obj)
