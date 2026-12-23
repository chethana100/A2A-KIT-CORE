"""`a2a-kit serve --config agent.yaml` | `a2a-kit card <url>` | `a2a-kit ask <url> "text"`"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="a2a-kit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="run an agent from its YAML config")
    s.add_argument("--config", required=True)
    c = sub.add_parser("card", help="print a remote agent's card")
    c.add_argument("url")
    a = sub.add_parser("ask", help="send one message to a remote agent")
    a.add_argument("url")
    a.add_argument("text")
    a.add_argument("--key", help="API key if the agent requires one")
    args = ap.parse_args(argv)

    if args.cmd == "serve":
        import os
        import uvicorn
        from a2a_kit.config import AgentConfig
        # The `a2a-kit` command does not put the current folder on Python's import path,
        # so `logic.use: examples.x:Y` would not be found. Add the folder you run from
        # and the folder holding the config file.
        for folder in (os.path.dirname(os.path.abspath(args.config)), os.getcwd()):
            if folder not in sys.path:
                sys.path.insert(0, folder)
        from a2a_kit.server import build_app
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
        cfg = AgentConfig.from_yaml(args.config)
        uvicorn.run(build_app(cfg), host=cfg.server.host, port=cfg.server.port, log_level="warning")
    elif args.cmd == "card":
        import httpx
        r = httpx.get(args.url.rstrip("/") + "/.well-known/agent-card.json", timeout=10)
        print(json.dumps(r.json(), indent=2))
    elif args.cmd == "ask":
        from a2a_kit.client import RemoteAgent

        async def run():
            async with RemoteAgent(args.url, api_key=args.key) as ag:
                async for ev in ag.stream(args.text):
                    print(f"[{ev.state}] {ev.text}")
        asyncio.run(run())


if __name__ == "__main__":
    main(sys.argv[1:])
