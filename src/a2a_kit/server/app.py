"""Build a ready-to-run ASGI app from an AgentConfig + any logic."""
from __future__ import annotations

from starlette.applications import Starlette
from starlette.middleware import Middleware

from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore

from a2a_kit.adapters import load_logic, to_logic
from a2a_kit.config import RPC_PATH, AgentConfig
from a2a_kit.contracts import LogicLike
from a2a_kit.security import ApiKeyMiddleware
from a2a_kit.server.bridge import LogicExecutor


def _task_store(config: AgentConfig):
    if config.task_store == "sqlite":
        from sqlalchemy.ext.asyncio import create_async_engine
        from a2a.server.tasks import DatabaseTaskStore
        return DatabaseTaskStore(create_async_engine(f"sqlite+aiosqlite:///{config.sqlite_path}"))
    return InMemoryTaskStore()


def build_app(config: AgentConfig, logic: LogicLike | None = None) -> Starlette:
    """`logic` may be passed directly (tests/embedding); otherwise config.logic.use is loaded."""
    resolved = to_logic(logic) if logic is not None else load_logic(config.logic.use, config.logic.options)
    card = config.to_agent_card()
    store = _task_store(config)
    handler = DefaultRequestHandler(
        agent_executor=LogicExecutor(resolved, store, config.history_tasks),
        task_store=store,
        agent_card=card,
    )
    routes = [*create_agent_card_routes(card), *create_jsonrpc_routes(handler, rpc_url=RPC_PATH)]
    middleware = []
    if config.auth.type == "api_key":
        secret = config.auth.secret()
        if not secret:
            raise RuntimeError(f"auth.type=api_key but env var {config.auth.key_env} is not set")
        middleware.append(Middleware(ApiKeyMiddleware, header=config.auth.header, secret=secret))
    return Starlette(routes=routes, middleware=middleware)
