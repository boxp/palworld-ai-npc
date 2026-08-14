#!/usr/bin/env python3
"""
Palworld AI NPC Bridge Server - Approach B
UE4SS Lua mod からのリクエストを受け取りLLMに問い合わせ、REST APIで返答する

UE4SS Lua mod (main.lua) → HTTP POST → このサーバー → LLM API → Palworld REST API
"""

import asyncio
import base64
import json
import logging
import os
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from typing import Optional

import httpx
import yaml

# approach-d の agent.py から設定・LLM・PalworldClient を再利用
sys.path.insert(0, str(Path(__file__).parent.parent / "approach-d"))
from agent import load_config, call_llm, PalworldClient


config = load_config(os.environ.get("NPC_CONFIG", "../approach-d/config.yaml"))
palworld_client = PalworldClient(config.palworld)


async def handle_npc_request(player: str, query: str) -> None:
    try:
        response = await call_llm(config.llm, config.npc.system_prompt, query)
        if len(response) > config.npc.max_response_length:
            response = response[: config.npc.max_response_length - 3] + "..."
        announce_msg = f"[{config.npc.name}] {response}"
        logging.info(f"Announcing: {announce_msg!r}")
        await palworld_client.announce(announce_msg)
    except Exception as e:
        logging.error(f"Error: {e}")


class BridgeHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/chat":
            self.send_response(404)
            self.end_headers()
            return

        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)
        try:
            data = json.loads(body)
            player = data.get("player", "Unknown")
            query = data.get("query", "")
            logging.info(f"Received: player={player!r} query={query!r}")
            asyncio.run(handle_npc_request(player, query))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')
        except Exception as e:
            logging.error(f"Bridge error: {e}")
            self.send_response(500)
            self.end_headers()

    def log_message(self, format, *args):
        pass  # suppress default access log


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    server = HTTPServer(("localhost", 8765), BridgeHandler)
    logging.info("NPC Bridge Server listening on localhost:8765")
    server.serve_forever()


if __name__ == "__main__":
    main()
