# A2A-KIT-CORE

### A reusable Python framework for Agent-to-Agent (A2A) communication

A2A-KIT-CORE is a modular Python library built on Google's official **A2A (Agent2Agent) SDK**. It provides a reusable communication layer that allows independently developed AI agents to discover, communicate with, and delegate tasks to one another.

Instead of implementing A2A communication separately for every project, developers can use this core package and focus on building their agents' actual logic.

---

## Why A2A-KIT-CORE?

When building multi-agent systems, communication between agents requires handling several things:

- Agent discovery through Agent Cards.
- Sending requests to remote agents.
- Receiving responses and streaming updates.
- Managing task states and conversations.
- Authentication and secure communication.
- Integrating different agent frameworks.

A2A-KIT-CORE provides reusable components for these responsibilities in one package.

## Key Features

- **Agent Card Generation:** Expose agent capabilities and endpoints.
- **Reusable Server:** Serve Python agents through the A2A protocol.
- **Remote Agent Client:** Discover and communicate with other agents.
- **Streaming Support:** Receive progress updates and responses.
- **Task Management:** Support task inspection and cancellation.
- **Authentication:** Optional API-key-based protection.
- **Framework Adapters:** Integrate custom Python logic, LangChain and LangGraph.
- **Persistence:** Optional SQLite support.
- **CLI:** Start agents and inspect their configurations through command-line tools.

## Architecture

```text
                 A2A-KIT-CORE
                       |
          +------------+------------+
          |            |            |
       Server       Client       Adapters
          |            |            |
      A2A Server   RemoteAgent   Custom Python
          |            |         LangChain
          |            |         LangGraph
          +------------+------------+
                       |
               Official A2A SDK
                       |
                Remote Agents
```

The core communication layer is separated from individual agent implementations. This allows the same infrastructure to be reused across different projects.

## Project Structure

```text
A2A-KIT-CORE/
│
├── src/
│   └── a2a_kit/
│       ├── adapters/
│       │   ├── custom.py
│       │   ├── langchain.py
│       │   └── langgraph.py
│       │
│       ├── client/
│       │   └── remote.py
│       │
│       ├── server/
│       │   ├── app.py
│       │   └── bridge.py
│       │
│       ├── cli.py
│       ├── config.py
│       ├── contracts.py
│       └── security.py
│
├── docs/
│   ├── CONFIGURATION.md
│   └── GETTING_STARTED.md
│
├── tests/
│
├── .env.example
├── pyproject.toml
└── README.md
```

## Installation

Clone the repository:

```bash
git clone https://github.com/chethana100/A2A-KIT-CORE.git
cd A2A-KIT-CORE
```

Create and activate a virtual environment:

**Windows:**
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**Linux / macOS:**
```bash
python -m venv .venv
source .venv/bin/activate
```

Install the package:

```bash
python -m pip install -e .
```

### Optional integrations

Install additional dependencies depending on your requirements:

```bash
pip install -e ".[langchain]"
pip install -e ".[langgraph]"
pip install -e ".[sqlite]"
pip install -e ".[dev]"
```

Install all optional integrations:

```bash
pip install -e ".[langchain,langgraph,sqlite,dev]"
```

## Quick Example

A simple custom Python agent can be implemented using the provided response contracts:

```python
from a2a_kit import Final, Progress

async def handle(task):
    yield Progress("Processing request...")

    yield Final(
        text=f"Received: {task.text}"
    )
```

The agent's processing logic can then be connected to the reusable A2A server.

## Agent Configuration

Each agent can have its own `agent.yaml` file describing its identity, endpoint and capabilities.

This separates agent configuration from the underlying communication infrastructure.

Example:

```yaml
agent:
  name: Calculator Agent
  description: Performs mathematical calculations
  version: "1.0.0"
server:
  host: 127.0.0.1
  port: 9001
skills:
  - id: calculate
    name: Calculate
    description: Evaluates a maths expression
logic:
  use: my_agent:handle   # the handle function in my_agent.py
```

See the documentation for the complete configuration format.

## Command Line Interface

A2A-KIT-CORE provides a CLI for common operations.

```bash
a2a-kit --help
```

Start an agent:

```bash
a2a-kit serve --config agent.yaml
```

Generate or inspect an Agent Card:

```bash
a2a-kit card --config agent.yaml
```

## Framework Integrations

| Integration | Purpose |
|---|---|
| Custom Python | Connect regular Python agent logic |
| LangChain | Connect LangChain-based agents |
| LangGraph | Connect graph-based agent workflows |

These integrations are optional, so projects only need to install the dependencies they use.

## Testing

Run the test suite:

```bash
pytest
```

## Documentation

- [Getting Started](docs/GETTING_STARTED.md)
- [Configuration Guide](docs/CONFIGURATION.md)

## Technology Stack

- Python
- Google's A2A Python SDK
- FastAPI / Uvicorn
- HTTPX
- Pydantic
- PyYAML
- LangChain (optional)
- LangGraph (optional)
- SQLite (optional)

## Project Status

**Version:** 0.1.0

The initial core implementation is available. Features and integrations may evolve as development continues.

## License

No open-source license has been selected yet. Reuse and redistribution permissions have not been established.

---

**Built to make Agent-to-Agent communication reusable, modular and easier to integrate.**
