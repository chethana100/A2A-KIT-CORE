# A2A-KIT-CORE

A reusable Python communication layer for connecting independently developed
agents over the [Agent2Agent (A2A) protocol](https://a2a-protocol.org/). It is
built on the official A2A Python SDK and keeps your agent's application logic
separate from its network interface.

## Features

- Serve plain Python agent logic through an A2A-compatible HTTP server.
- Discover agents through their Agent Cards.
- Stream progress and final results.
- Resume tasks that need input, inspect task state, and cancel running tasks.
- Protect endpoints with API-key authentication while keeping the Agent Card
  public.
- Persist tasks in memory by default, or use the optional SQLite task store.
- Connect to remote agents with `RemoteAgent` and configure named peers in YAML.
- Add optional LangChain and LangGraph adapters without requiring either
  framework for core use.

## Requirements and installation

Python 3.10 or later is required.

Install the core package in your environment:

```bash
python -m pip install a2a-kit-core
```

For local development from a checkout:

```bash
python -m pip install -e ".[dev]"
```

Install only the optional integrations you need:

```bash
python -m pip install "a2a-kit-core[langchain]"
python -m pip install "a2a-kit-core[langgraph]"
python -m pip install "a2a-kit-core[sqlite]"
```

## Write an agent

Implement an async function or async generator using the framework-neutral
contract:

```python
# my_agent.py
from a2a_kit import Final, Progress


async def handle(task):
    yield Progress("Processing request...")
    yield Final(text=f"Received: {task.text}")
```

The function receives a `TaskInput` with `text`, `history`, `context_id`,
`task_id`, and `metadata`. Logic may yield `Progress`, `NeedInput`, `Final`, or
`Failed`. Returning a plain string is also supported.

Describe the agent in `agent.yaml`:

```yaml
agent:
  name: Example Agent
  description: Receives a message and echoes it back.
server:
  host: 127.0.0.1
  port: 9001
skills:
  - id: echo
    name: Echo
    description: Echoes the caller's message.
    tags: [example]
logic:
  use: my_agent:handle
```

Start it from the directory containing `my_agent.py` and `agent.yaml`:

```bash
a2a-kit serve --config agent.yaml
```

The CLI adds the configuration directory and current working directory to the
import path so a local module can be used as `logic.use`.

## Connect to a remote agent

```python
import asyncio

from a2a_kit.client import RemoteAgent


async def main():
    async with RemoteAgent("http://localhost:9001") as agent:
        reply = await agent.ask("Hello")
        print(reply.text)


asyncio.run(main())
```

`reply` provides the task `state`, response `text`, structured `data`, task and
context IDs, and collected progress messages. For event-by-event updates, use
`agent.stream(text)`. Pass `api_key="..."` to `RemoteAgent` when the remote agent
requires authentication.

## Architecture

```text
Your agent logic
    └── TaskInput / Progress / NeedInput / Final / Failed
          └── a2a_kit adapter and server bridge
                └── official A2A Python SDK
                      └── HTTP JSON-RPC, streaming, and Agent Cards

Your client
    └── RemoteAgent
          └── official A2A Python SDK
```

The built-in `custom` adapter normalizes functions and `.handle(task)` objects.
`LangChainLogic` and `LangGraphLogic` are separate optional modules; install
their matching extras to use those frameworks.

## Configuration and operations

See [Getting Started](docs/GETTING_STARTED.md) for a complete configuration
example, and [Configuration](docs/CONFIGURATION.md) for authentication, peer
discovery, and persistence settings.

Useful CLI commands:

```bash
a2a-kit card http://localhost:9001
a2a-kit ask http://localhost:9001 "Hello"
```

## Tests

```bash
python -m pip install -e ".[dev,sqlite]"
python -m pytest
```

The test suite uses local stand-in agents and does not require external model
APIs or API credentials.

## License

No license has been selected for this repository yet. Until a license is added,
do not assume that redistribution or reuse is permitted.
