import socket
import threading
import time

import pytest
import uvicorn

from a2a_kit import AgentConfig
from a2a_kit.server import build_app


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Running:
    def __init__(self, cfg_dict, logic=None):
        self.port = free_port()
        cfg_dict = {**cfg_dict, "server": {"port": self.port}}
        self.cfg = AgentConfig.model_validate(cfg_dict)
        self.url = f"http://127.0.0.1:{self.port}"
        self.server = uvicorn.Server(
            uvicorn.Config(build_app(self.cfg, logic), port=self.port, log_level="error")
        )
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self):
        self.thread.start()
        for _ in range(100):
            if self.server.started:
                return self
            time.sleep(0.05)
        raise RuntimeError("server did not start")

    def __exit__(self, *args):
        self.server.should_exit = True
        self.thread.join(5)


def base_cfg(**extra):
    return {
        "agent": {"name": "Test Agent", "description": "for tests"},
        "skills": [{"id": "test", "name": "Test", "description": "test capability"}],
        "logic": {"use": "unused:unused"},
        **extra,
    }


@pytest.fixture
def serve():
    started = []

    def start(logic, **extra):
        running = Running(base_cfg(**extra), logic).__enter__()
        started.append(running)
        return running

    yield start
    for running in started:
        running.__exit__()
