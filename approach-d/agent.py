#!/usr/bin/env python3
"""
Palworld AI NPC Agent - Approach D
外部エージェント + REST API でAI NPCを実現するPOC

動作フロー:
  1. サーバーログファイルを tail -f 形式で監視
  2. プレイヤーのチャット "!npc <message>" を検知
  3. LLM APIに送信して返答を生成
  4. Palworld REST API /v1/api/announce でサーバーに投稿
"""

import asyncio
import base64
import logging
import os
import re
import sys
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import httpx
import yaml


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

@dataclass
class PalworldConfig:
    host: str
    port: int
    admin_password: str
    log_file: str


@dataclass
class LLMConfig:
    backend: str
    openai_api_key: str
    openai_model: str
    ollama_host: str
    ollama_model: str
    anthropic_api_key: str
    anthropic_model: str


@dataclass
class NPCConfig:
    name: str
    trigger_command: str
    system_prompt: str
    rate_limit_seconds: int
    max_response_length: int


@dataclass
class Config:
    palworld: PalworldConfig
    llm: LLMConfig
    npc: NPCConfig
    log_level: str
    log_file: str


def load_config(path: str = "config.yaml") -> Config:
    with open(path) as f:
        raw = yaml.safe_load(f)

    pw = raw["palworld"]
    llm_raw = raw["llm"]
    npc_raw = raw["npc"]

    return Config(
        palworld=PalworldConfig(
            host=pw["host"],
            port=pw["port"],
            admin_password=pw["admin_password"],
            log_file=pw["log_file"],
        ),
        llm=LLMConfig(
            backend=llm_raw["backend"],
            openai_api_key=os.environ.get("OPENAI_API_KEY", llm_raw.get("openai", {}).get("api_key", "")),
            openai_model=llm_raw.get("openai", {}).get("model", "gpt-4o-mini"),
            ollama_host=llm_raw.get("ollama", {}).get("host", "http://localhost:11434"),
            ollama_model=llm_raw.get("ollama", {}).get("model", "llama3.2"),
            anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY", llm_raw.get("anthropic", {}).get("api_key", "")),
            anthropic_model=llm_raw.get("anthropic", {}).get("model", "claude-haiku-4-5-20251001"),
        ),
        npc=NPCConfig(
            name=npc_raw["name"],
            trigger_command=npc_raw["trigger_command"],
            system_prompt=npc_raw["system_prompt"],
            rate_limit_seconds=npc_raw["rate_limit_seconds"],
            max_response_length=npc_raw["max_response_length"],
        ),
        log_level=raw.get("logging", {}).get("level", "INFO"),
        log_file=raw.get("logging", {}).get("file", "npc_agent.log"),
    )


# ---------------------------------------------------------------------------
# Palworld REST API client
# ---------------------------------------------------------------------------

class PalworldClient:
    def __init__(self, cfg: PalworldConfig):
        self.base_url = f"http://{cfg.host}:{cfg.port}"
        credentials = base64.b64encode(f"admin:{cfg.admin_password}".encode()).decode()
        self.headers = {
            "Authorization": f"Basic {credentials}",
            "Content-Type": "application/json",
        }

    async def get_info(self) -> dict:
        async with httpx.AsyncClient() as client:
            r = await client.get(f"{self.base_url}/v1/api/info", headers=self.headers, timeout=10)
            r.raise_for_status()
            return r.json()

    async def get_players(self) -> list[dict]:
        async with httpx.AsyncClient() as client:
            r = await client.get(f"{self.base_url}/v1/api/players", headers=self.headers, timeout=10)
            r.raise_for_status()
            return r.json().get("players", [])

    async def announce(self, message: str) -> None:
        async with httpx.AsyncClient() as client:
            r = await client.post(
                f"{self.base_url}/v1/api/announce",
                headers=self.headers,
                json={"message": message},
                timeout=10,
            )
            r.raise_for_status()


# ---------------------------------------------------------------------------
# LLM backends
# ---------------------------------------------------------------------------

async def call_llm_openai(cfg: LLMConfig, system_prompt: str, user_message: str) -> str:
    from openai import AsyncOpenAI
    client = AsyncOpenAI(api_key=cfg.openai_api_key)
    response = await client.chat.completions.create(
        model=cfg.openai_model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
        max_tokens=300,
        temperature=0.7,
    )
    return response.choices[0].message.content.strip()


async def call_llm_ollama(cfg: LLMConfig, system_prompt: str, user_message: str) -> str:
    async with httpx.AsyncClient() as client:
        r = await client.post(
            f"{cfg.ollama_host}/api/chat",
            json={
                "model": cfg.ollama_model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message},
                ],
                "stream": False,
            },
            timeout=60,
        )
        r.raise_for_status()
        return r.json()["message"]["content"].strip()


async def call_llm_anthropic(cfg: LLMConfig, system_prompt: str, user_message: str) -> str:
    import anthropic
    client = anthropic.AsyncAnthropic(api_key=cfg.anthropic_api_key)
    message = await client.messages.create(
        model=cfg.anthropic_model,
        max_tokens=300,
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}],
    )
    return message.content[0].text.strip()


async def call_llm(cfg: LLMConfig, system_prompt: str, user_message: str) -> str:
    if cfg.backend == "openai":
        return await call_llm_openai(cfg, system_prompt, user_message)
    elif cfg.backend == "ollama":
        return await call_llm_ollama(cfg, system_prompt, user_message)
    elif cfg.backend == "anthropic":
        return await call_llm_anthropic(cfg, system_prompt, user_message)
    else:
        raise ValueError(f"Unknown LLM backend: {cfg.backend}")


# ---------------------------------------------------------------------------
# Log file monitor
# ---------------------------------------------------------------------------

# Palworld dedicated serverのチャットログパターン例:
# [2026.08.14-08.00.00:000][  0]LogPalChat: [PlayerName]: !npc こんにちは
# ※実際のパターンはサーバーバージョンにより異なる可能性あり
CHAT_PATTERNS = [
    # Pattern 1: LogPalChat形式
    re.compile(r"\[.+?\]\[.+?\]LogPalChat: \[(.+?)\]: (.+)"),
    # Pattern 2: より一般的なパターン
    re.compile(r"LogPalChat: \[(.+?)\]: (.+)"),
    # Pattern 3: RCON形式
    re.compile(r"ChatMessage: Player=(.+?), Message=(.+)"),
]


def parse_chat_line(line: str) -> Optional[tuple[str, str]]:
    """ログ行からプレイヤー名とメッセージを抽出する。マッチしなければNone。"""
    for pattern in CHAT_PATTERNS:
        m = pattern.search(line)
        if m:
            return m.group(1).strip(), m.group(2).strip()
    return None


async def tail_log_file(log_path: str):
    """ログファイルをtail -fしてチャット行をyieldする非同期ジェネレータ。"""
    path = Path(log_path)

    # ファイルが存在するまで待機
    while not path.exists():
        logging.warning(f"Log file not found: {log_path} — waiting...")
        await asyncio.sleep(5)

    with open(path, "r", encoding="utf-8", errors="replace") as f:
        # 起動時は末尾にシーク（既存ログをスキップ）
        f.seek(0, 2)
        logging.info(f"Monitoring log file: {log_path}")

        while True:
            line = f.readline()
            if line:
                yield line.rstrip()
            else:
                await asyncio.sleep(0.2)


# ---------------------------------------------------------------------------
# Main agent loop
# ---------------------------------------------------------------------------

class NPCAgent:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.palworld = PalworldClient(cfg.palworld)
        self._rate_limits: dict[str, float] = defaultdict(float)

    def _is_rate_limited(self, player: str) -> bool:
        last = self._rate_limits.get(player, 0)
        return (time.time() - last) < self.cfg.npc.rate_limit_seconds

    def _update_rate_limit(self, player: str) -> None:
        self._rate_limits[player] = time.time()

    def _extract_npc_query(self, message: str) -> Optional[str]:
        cmd = self.cfg.npc.trigger_command
        stripped = message.strip()
        lower = stripped.lower()
        cmd_lower = cmd.lower()
        if not lower.startswith(cmd_lower):
            return None
        # Ensure the trigger is followed by whitespace or end-of-string (not a longer word like !npcfoo)
        rest = stripped[len(cmd):]
        if rest and not rest[0].isspace():
            return None
        query = rest.strip()
        return query if query else None

    async def _handle_chat(self, player: str, message: str) -> None:
        query = self._extract_npc_query(message)
        if query is None:
            return

        logging.info(f"NPC trigger from {player}: {query!r}")

        if self._is_rate_limited(player):
            logging.debug(f"Rate limited: {player}")
            return

        self._update_rate_limit(player)

        try:
            response = await call_llm(self.cfg.llm, self.cfg.npc.system_prompt, query)
            # 長すぎる場合は切り詰め
            if len(response) > self.cfg.npc.max_response_length:
                response = response[: self.cfg.npc.max_response_length - 3] + "..."

            announce_msg = f"[{self.cfg.npc.name}] {response}"
            logging.info(f"Announcing: {announce_msg!r}")
            await self.palworld.announce(announce_msg)

        except Exception as e:
            logging.error(f"Error handling NPC request from {player}: {e}")

    async def run(self) -> None:
        logging.info("=== Palworld AI NPC Agent (Approach D) starting ===")

        # REST API接続確認
        try:
            info = await self.palworld.get_info()
            logging.info(f"Connected to Palworld server: {info}")
        except Exception as e:
            logging.warning(f"Could not connect to REST API: {e} — continuing anyway")

        # ログ監視ループ
        async for line in tail_log_file(self.cfg.palworld.log_file):
            parsed = parse_chat_line(line)
            if parsed:
                player, message = parsed
                await self._handle_chat(player, message)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def setup_logging(level: str, log_file: str) -> None:
    fmt = "%(asctime)s [%(levelname)s] %(message)s"
    handlers = [
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(log_file, encoding="utf-8"),
    ]
    logging.basicConfig(level=getattr(logging, level.upper(), logging.INFO), format=fmt, handlers=handlers)


def main() -> None:
    config_path = os.environ.get("NPC_CONFIG", "config.yaml")
    cfg = load_config(config_path)
    setup_logging(cfg.log_level, cfg.log_file)

    agent = NPCAgent(cfg)
    asyncio.run(agent.run())


if __name__ == "__main__":
    main()
