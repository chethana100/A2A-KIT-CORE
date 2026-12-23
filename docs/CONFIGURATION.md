# Configuration

Agents are configured with a YAML file loaded by `a2a-kit serve --config`.
Unknown application-specific logic belongs in your own importable Python
module, referenced by `logic.use`.

## Server and capabilities

```yaml
agent:
  name: Reports Agent
  description: Produces a report from user-provided text.
  version: 1.0.0
  organization: Example Organization
server:
  host: 127.0.0.1
  port: 9001
  public_url: https://agents.example.com
streaming: true
skills:
  - id: report
    name: Report
    description: Creates a report.
    tags: [reports]
logic:
  use: my_agent:handle
```

`public_url` is optional and should be set to the externally reachable base URL
when the configured bind address is not the address other agents should use.
The advertised JSON-RPC interface is available at `/a2a`; the Agent Card is at
`/.well-known/agent-card.json`.

## Authentication

API-key authentication is optional and disabled by default. Configure an
environment-variable name; do not put the secret itself in YAML:

```yaml
auth:
  type: api_key
  header: X-API-Key
  key_env: MY_AGENT_API_KEY
```

Set `MY_AGENT_API_KEY` in the server process environment before starting the
agent. The Agent Card remains public and advertises the API-key security
scheme. The remote client sends the key when constructed with
`RemoteAgent(url, api_key="...")`.

## Peers

Declare remote agents that your logic needs to call:

```yaml
peers:
  billing:
    url: https://billing.example.com
    key_env: BILLING_AGENT_API_KEY
    header: X-API-Key
```

Load the config and obtain an authenticated client with
`config.peer("billing")`. The peer's key is read from the named environment
variable. Always close the returned `RemoteAgent`, for example with `async
with`.

## Task persistence

Tasks are kept in memory by default. To persist them in SQLite, install the
optional dependency and set:

```yaml
task_store: sqlite
sqlite_path: a2a_tasks.db
```

Install the extra with `python -m pip install "a2a-kit-core[sqlite]"`. The
SQLite file is created by the server process as needed.

## Conversation memory

When a caller reuses a `context_id`, `task.history` contains the questions and
answers of earlier tasks in that conversation, oldest first. Progress notes and
error messages are left out. The 20 most recent tasks are remembered by default:

```yaml
history_tasks: 20   # 0 to 100; 0 remembers nothing between tasks
```

The memory lives in the task store, so with `task_store: memory` it is lost when
the server stops. Use `sqlite` to keep it.

The LangChain and LangGraph adapters send only the latest message to your chain
or graph. Pass `build_input` to include `task.history`.

All callers of an agent share one task store. Anyone with access to the agent can
list its stored tasks and continue any conversation, so don't treat
conversations as private between callers. Run separate agents if they must be.
