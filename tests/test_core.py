import asyncio
import threading

import httpx
import pytest
from pydantic import ValidationError

from a2a_kit import AgentConfig, Failed, Final, NeedInput, Progress
from a2a_kit.client import RemoteAgent, RemoteAgentError
from conftest import Running, base_cfg


def test_config_requires_at_least_one_skill():
    config = base_cfg()
    config["skills"] = []

    with pytest.raises(ValidationError):
        AgentConfig.model_validate(config)


def test_config_rejects_unknown_settings():
    with pytest.raises(ValidationError, match="auht"):
        AgentConfig.model_validate(base_cfg(auht={"type": "api_key"}))
    with pytest.raises(ValidationError, match="key_evn"):
        AgentConfig.model_validate(base_cfg(auth={"type": "api_key", "key_evn": "MY_KEY"}))


async def test_agent_card_advertises_a2a_protocol_v1(serve):
    running = serve(lambda task: "hello")

    response = httpx.get(f"{running.url}/.well-known/agent-card.json")
    response.raise_for_status()
    card = response.json()

    assert card["name"] == "Test Agent"
    interface = card["supportedInterfaces"][0]
    assert interface["protocolBinding"] == "JSONRPC"
    assert interface["protocolVersion"] == "1.0"
    assert interface["url"] == f"{running.url}/a2a"


async def test_plain_async_logic_returns_reply(serve):
    async def logic(task):
        return f"echo: {task.text}"

    async with RemoteAgent(serve(logic).url) as agent:
        reply = await agent.ask("hello")

    assert reply.ok
    assert reply.text == "echo: hello"


async def test_async_generator_streams_progress_and_structured_result(serve):
    async def logic(task):
        yield Progress("working")
        yield Final(text="done", data={"count": 3})

    async with RemoteAgent(serve(logic).url) as agent:
        events = [event async for event in agent.stream("start")]
        reply = await agent.ask("start")

    assert any(event.text == "working" for event in events)
    assert reply.ok
    assert reply.progress == ["working"]
    assert reply.text == "done"
    assert reply.data == [{"count": 3.0}]


async def test_need_input_resumes_task_with_history(serve):
    async def logic(task):
        if not task.history:
            yield NeedInput("Which city?")
        else:
            yield Final(text=f"{task.history[-1].text} / {task.text}")

    async with RemoteAgent(serve(logic).url) as agent:
        first = await agent.ask("weather")
        second = await agent.ask(
            "Pune", context_id=first.context_id, task_id=first.task_id
        )

    assert first.needs_input
    assert first.text == "Which city?"
    assert second.ok
    assert second.text == "Which city? / Pune"


async def test_failed_logic_returns_failed_task(serve):
    async def logic(task):
        return Failed("cannot process")

    async with RemoteAgent(serve(logic).url) as agent:
        reply = await agent.ask("request")

    assert reply.state == "failed"
    assert reply.text == "cannot process"


async def test_exception_in_agent_logic_does_not_break_server(serve):
    async def logic(task):
        if task.text == "fail":
            raise ValueError("invalid input")
        return "ok"

    async with RemoteAgent(serve(logic).url) as agent:
        failed = await agent.ask("fail")
        succeeded = await agent.ask("next")

    assert failed.state == "failed"
    assert failed.text == "Agent error: internal error"  # details stay in the server log
    assert succeeded.ok
    assert succeeded.text == "ok"


async def test_api_key_protects_rpc_but_leaves_agent_card_public(serve, monkeypatch):
    monkeypatch.setenv("A2A_TEST_KEY", "local-test-key")
    running = serve(
        lambda task: "protected",
        auth={"type": "api_key", "key_env": "A2A_TEST_KEY"},
    )

    assert httpx.get(f"{running.url}/.well-known/agent-card.json").status_code == 200
    assert httpx.post(f"{running.url}/a2a", json={}).status_code == 401

    async with RemoteAgent(running.url, api_key="local-test-key") as agent:
        reply = await agent.ask("request")

    assert reply.ok
    assert reply.text == "protected"


def test_api_key_auth_fails_fast_if_secret_is_missing(monkeypatch):
    monkeypatch.delenv("A2A_MISSING_TEST_KEY", raising=False)
    config = AgentConfig.model_validate(
        base_cfg(auth={"type": "api_key", "key_env": "A2A_MISSING_TEST_KEY"})
    )

    with pytest.raises(RuntimeError, match="A2A_MISSING_TEST_KEY"):
        from a2a_kit.server import build_app

        build_app(config, lambda task: "unused")


async def test_peer_config_creates_authenticated_remote_client(serve, monkeypatch):
    monkeypatch.setenv("A2A_PEER_TEST_KEY", "peer-test-key")
    target = serve(
        lambda task: "peer response",
        auth={"type": "api_key", "key_env": "A2A_PEER_TEST_KEY"},
    )
    caller = AgentConfig.model_validate(
        base_cfg(peers={"target": {"url": target.url, "key_env": "A2A_PEER_TEST_KEY"}})
    )

    async with caller.peer("target") as peer:
        reply = await peer.ask("hello")

    assert reply.text == "peer response"
    with pytest.raises(KeyError, match="unknown peer"):
        caller.peer("missing")


async def test_cancel_stops_running_task(serve):
    async def logic(task):
        yield Progress("started")
        await asyncio.sleep(30)
        yield Final(text="too late")

    async with RemoteAgent(serve(logic).url) as agent:
        stream = agent.stream("long task")
        task_id = None
        async for event in stream:
            task_id = event.task_id or task_id
            if event.text == "started":
                break

        result = await agent.cancel(task_id)
        await stream.aclose()
        current = await agent.get_task(task_id)

    assert result.state == "canceled"
    assert current.state == "canceled"


async def test_unreachable_agent_raises_clear_client_error():
    with pytest.raises(RemoteAgentError, match="Cannot reach"):
        async with RemoteAgent("http://127.0.0.1:1"):
            pass


async def test_sqlite_task_store_persists_tasks_across_server_restarts(tmp_path):
    pytest.importorskip("aiosqlite")
    database_path = str(tmp_path / "tasks.db")

    with Running(base_cfg(task_store="sqlite", sqlite_path=database_path), lambda task: "saved") as first:
        async with RemoteAgent(first.url) as agent:
            reply = await agent.ask("save this task")

    with Running(base_cfg(task_store="sqlite", sqlite_path=database_path), lambda task: "unused") as second:
        async with RemoteAgent(second.url) as agent:
            restored = await agent.get_task(reply.task_id)

    assert restored.state == "completed"
    assert restored.text == "saved"


@pytest.mark.parametrize("message, phrase", [
    ("429 RESOURCE_EXHAUSTED for project secret-project", "quota exceeded"),
    ("503 UNAVAILABLE at 10.0.0.5", "overloaded"),
    ("401 bad key s3cret-key", "authentication"),
    ("db password=s3cret-key at /srv/app", "internal error"),
])
def test_public_error_never_contains_exception_text(message, phrase):
    from a2a_kit.errors import public_error
    text = public_error(RuntimeError(message))
    assert phrase in text
    for private in ("secret-project", "10.0.0.5", "s3cret-key", "/srv/app"):
        assert private not in text


# ---- plain functions must not block the server --------------------------------
async def test_plain_function_does_not_block_other_requests(serve):
    release = threading.Event()

    def slow(task):
        release.wait(10)
        return "slow done"

    running = serve(slow)
    async with RemoteAgent(running.url) as agent:
        pending = asyncio.create_task(agent.ask("go"))
        try:
            await asyncio.sleep(0.3)
            async with httpx.AsyncClient(timeout=3) as http:
                card = await http.get(f"{running.url}/.well-known/agent-card.json")
            assert card.status_code == 200
            assert not pending.done()
        finally:
            release.set()
        assert (await pending).text == "slow done"


async def test_async_logic_stays_on_the_event_loop(serve):
    class AsyncCallable:
        async def __call__(self, task):
            asyncio.get_running_loop()
            return threading.current_thread().name

    async def function(task):
        return threading.current_thread().name

    for logic in (AsyncCallable(), function):
        async with RemoteAgent(serve(logic).url) as agent:
            assert not (await agent.ask("x")).text.startswith("asyncio_")


async def test_plain_function_error_becomes_failed_task(serve):
    def broken(task):
        raise ValueError("private detail")

    async with RemoteAgent(serve(broken).url) as agent:
        reply = await agent.ask("x")
    assert reply.state == "failed" and "private detail" not in reply.text


# ---- memory across tasks of one conversation -----------------------------------
async def remember(task):
    """Answers with the history it was given."""
    if task.text == "crash":
        raise ValueError("boom")
    if task.text == "data":
        yield Final(data={"n": 1})
        return
    if task.text == "ask":
        yield NeedInput("Which one?")
        return
    yield Progress("thinking")
    yield Final(text=" | ".join(f"{t.role}:{t.text}" for t in task.history) or "empty")


async def test_new_task_sees_earlier_tasks_of_the_same_conversation(serve):
    async with RemoteAgent(serve(remember).url) as agent:
        first = await agent.ask("one")
        second = await agent.ask("two", context_id=first.context_id)
        third = await agent.ask("three", context_id=first.context_id)
    assert first.text == "empty"
    assert second.task_id != first.task_id
    assert second.text == "user:one | agent:empty"          # no "thinking" progress note
    assert third.text == f"user:one | agent:empty | user:two | agent:{second.text}"


async def test_conversations_do_not_see_each_other(serve):
    async with RemoteAgent(serve(remember).url) as agent:
        await agent.ask("one")
        other = await agent.ask("two")
    assert other.text == "empty"


async def test_memory_keeps_questions_and_data_but_not_error_text(serve):
    async with RemoteAgent(serve(remember).url) as agent:
        first = await agent.ask("data")
        for text in ("crash", "ask"):
            await agent.ask(text, context_id=first.context_id)
        last = await agent.ask("end", context_id=first.context_id)
    assert last.text == 'user:data | agent:{"n": 1.0} | user:crash | user:ask | agent:Which one?'


@pytest.mark.parametrize("limit, expected", [(0, "empty"), (1, "user:two | agent:")])
async def test_history_tasks_limits_the_memory(serve, limit, expected):
    async with RemoteAgent(serve(remember, history_tasks=limit).url) as agent:
        first = await agent.ask("one")
        await agent.ask("two", context_id=first.context_id)
        third = await agent.ask("three", context_id=first.context_id)
    assert third.text.startswith(expected) and "user:one" not in third.text.split(" | ")[0]


async def test_memory_survives_a_restart_with_sqlite(tmp_path):
    pytest.importorskip("aiosqlite")
    config = base_cfg(task_store="sqlite", sqlite_path=str(tmp_path / "tasks.db"))
    with Running(config, remember) as server:
        async with RemoteAgent(server.url) as agent:
            first = await agent.ask("one")
    with Running(config, remember) as server:
        async with RemoteAgent(server.url) as agent:
            second = await agent.ask("two", context_id=first.context_id)
    assert second.text == "user:one | agent:empty"
