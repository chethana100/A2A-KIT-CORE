# Getting started

This guide creates a plain Python agent and runs it over A2A.

## 1. Install the package

```bash
python -m venv .venv
```

Activate the virtual environment using the command for your shell, then run:

```bash
python -m pip install a2a-kit-core
```

## 2. Implement agent logic

Create `my_agent.py`:

```python
from a2a_kit import Final, Progress


async def handle(task):
    yield Progress("Processing request...")
    yield Final(text=f"Received: {task.text}")
```

The handler receives a `TaskInput`. Its `history` contains earlier
conversation turns, while `context_id` identifies the conversation. A handler
can return a string or yield `Progress`, `NeedInput`, `Final`, and `Failed`
updates.

## 3. Describe the agent

Create `agent.yaml` in the same directory:

```yaml
agent:
  name: Example Agent
  description: Receives a message and echoes it back.
  version: 0.1.0
server:
  host: 127.0.0.1
  port: 9001
skills:
  - id: echo
    name: Echo
    description: Echoes a message.
    tags: [example]
logic:
  use: my_agent:handle
```

## 4. Start and discover the agent

```bash
a2a-kit serve --config agent.yaml
```

In another terminal, inspect its public Agent Card:

```bash
a2a-kit card http://localhost:9001
```

## 5. Call it from Python

```python
import asyncio

from a2a_kit.client import RemoteAgent


async def main():
    async with RemoteAgent("http://localhost:9001") as agent:
        async for event in agent.stream("Hello"):
            print(event.state, event.text)


asyncio.run(main())
```

For a single final result, use `await agent.ask("Hello")`. The returned `Reply`
exposes `text`, `data`, `state`, `task_id`, `context_id`, and `progress`.
