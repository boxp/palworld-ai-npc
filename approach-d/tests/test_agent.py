"""
Unit tests for approach-d/agent.py

Tests cover:
- Chat log parsing (all patterns + no-match)
- NPC command extraction
- Rate limiting
- LLM/API failure handling
"""

import asyncio
import time
import unittest
from dataclasses import dataclass
from typing import Optional
from unittest.mock import AsyncMock, MagicMock, patch

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agent import (
    LLMConfig,
    NPCAgent,
    NPCConfig,
    PalworldConfig,
    Config,
    parse_chat_line,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_config(trigger_command: str = "!npc", rate_limit_seconds: int = 10) -> Config:
    return Config(
        palworld=PalworldConfig(
            host="localhost",
            port=8212,
            admin_password="test",
            log_file="/tmp/test.log",
        ),
        llm=LLMConfig(
            backend="openai",
            openai_api_key="test-key",
            openai_model="gpt-4o-mini",
            ollama_host="http://localhost:11434",
            ollama_model="llama3.2",
            anthropic_api_key="",
            anthropic_model="claude-haiku-4-5-20251001",
        ),
        npc=NPCConfig(
            name="Pal NPC",
            trigger_command=trigger_command,
            system_prompt="You are a Palworld NPC.",
            rate_limit_seconds=rate_limit_seconds,
            max_response_length=200,
        ),
        log_level="WARNING",
        log_file="/tmp/npc_test.log",
    )


# ---------------------------------------------------------------------------
# parse_chat_line tests
# ---------------------------------------------------------------------------

class TestParseChatLine(unittest.TestCase):

    def test_pattern1_logpalchat(self):
        line = "[2026.08.14-08.00.00:000][  0]LogPalChat: [Alice]: !npc hello"
        result = parse_chat_line(line)
        self.assertIsNotNone(result)
        player, message = result
        self.assertEqual(player, "Alice")
        self.assertEqual(message, "!npc hello")

    def test_pattern2_generic(self):
        line = "LogPalChat: [Bob]: !npc こんにちは"
        result = parse_chat_line(line)
        self.assertIsNotNone(result)
        player, message = result
        self.assertEqual(player, "Bob")
        self.assertEqual(message, "!npc こんにちは")

    def test_pattern3_rcon(self):
        line = "ChatMessage: Player=Charlie, Message=!npc test"
        result = parse_chat_line(line)
        self.assertIsNotNone(result)
        player, message = result
        self.assertEqual(player, "Charlie")
        self.assertEqual(message, "!npc test")

    def test_no_match_returns_none(self):
        self.assertIsNone(parse_chat_line("Random server log line"))
        self.assertIsNone(parse_chat_line(""))
        self.assertIsNone(parse_chat_line("[2026.08.14-08.00.00:000] Server started"))

    def test_player_name_with_spaces(self):
        line = "LogPalChat: [Player One]: !npc hi"
        result = parse_chat_line(line)
        self.assertIsNotNone(result)
        player, _ = result
        self.assertEqual(player, "Player One")

    def test_message_with_unicode(self):
        line = "[2026.08.14-08.00.00:000][  0]LogPalChat: [田中]: !npc パルワールドって楽しい？"
        result = parse_chat_line(line)
        self.assertIsNotNone(result)
        player, message = result
        self.assertEqual(player, "田中")
        self.assertIn("パルワールド", message)


# ---------------------------------------------------------------------------
# NPCAgent._extract_npc_query tests
# ---------------------------------------------------------------------------

class TestExtractNpcQuery(unittest.TestCase):

    def setUp(self):
        self.agent = NPCAgent(make_config(trigger_command="!npc"))

    def test_valid_trigger(self):
        result = self.agent._extract_npc_query("!npc hello world")
        self.assertEqual(result, "hello world")

    def test_trigger_only_no_query(self):
        result = self.agent._extract_npc_query("!npc")
        self.assertIsNone(result)

    def test_trigger_with_whitespace_only(self):
        result = self.agent._extract_npc_query("!npc   ")
        self.assertIsNone(result)

    def test_different_trigger(self):
        agent = NPCAgent(make_config(trigger_command="@bot"))
        result = agent._extract_npc_query("@bot what is the weather?")
        self.assertEqual(result, "what is the weather?")

    def test_wrong_trigger_returns_none(self):
        result = self.agent._extract_npc_query("hello world")
        self.assertIsNone(result)
        result = self.agent._extract_npc_query("!help")
        self.assertIsNone(result)
        # !npcfoo must NOT match !npc (no word boundary)
        result = self.agent._extract_npc_query("!npcfoo")
        self.assertIsNone(result)
        result = self.agent._extract_npc_query("!npcfoo bar baz")
        self.assertIsNone(result)

    def test_leading_whitespace_in_message_is_stripped(self):
        # Leading spaces before the trigger should be trimmed, still matching
        result = self.agent._extract_npc_query("  !npc hello")
        self.assertEqual(result, "hello")

    def test_message_that_is_prefix_concatenated_does_not_match(self):
        # e.g. "!npc2" or "!npcbot" should not trigger
        result = self.agent._extract_npc_query("!npc2 hello")
        self.assertIsNone(result)
        result = self.agent._extract_npc_query("!npcbot")
        self.assertIsNone(result)

    def test_case_insensitive_trigger(self):
        result = self.agent._extract_npc_query("!NPC hello")
        self.assertEqual(result, "hello")

    def test_japanese_query(self):
        result = self.agent._extract_npc_query("!npc こんにちは")
        self.assertEqual(result, "こんにちは")


# ---------------------------------------------------------------------------
# Rate limiting tests
# ---------------------------------------------------------------------------

class TestRateLimiting(unittest.TestCase):

    def setUp(self):
        self.agent = NPCAgent(make_config(rate_limit_seconds=5))

    def test_first_request_not_rate_limited(self):
        self.assertFalse(self.agent._is_rate_limited("Alice"))

    def test_immediate_second_request_is_rate_limited(self):
        self.agent._update_rate_limit("Alice")
        self.assertTrue(self.agent._is_rate_limited("Alice"))

    def test_different_players_independent(self):
        self.agent._update_rate_limit("Alice")
        self.assertFalse(self.agent._is_rate_limited("Bob"))

    def test_rate_limit_expires(self):
        self.agent._rate_limits["Alice"] = time.time() - 10  # 10 seconds ago
        self.assertFalse(self.agent._is_rate_limited("Alice"))

    def test_zero_rate_limit_never_blocks(self):
        agent = NPCAgent(make_config(rate_limit_seconds=0))
        agent._update_rate_limit("Alice")
        self.assertFalse(agent._is_rate_limited("Alice"))


# ---------------------------------------------------------------------------
# _handle_chat integration tests (mocked LLM + REST API)
# ---------------------------------------------------------------------------

class TestHandleChat(unittest.IsolatedAsyncioTestCase):

    def _make_agent(self, rate_limit_seconds=10):
        cfg = make_config(rate_limit_seconds=rate_limit_seconds)
        agent = NPCAgent(cfg)
        agent.palworld = AsyncMock()
        agent.palworld.announce = AsyncMock()
        return agent

    async def test_npc_trigger_calls_llm_and_announces(self):
        agent = self._make_agent()
        with patch("agent.call_llm", new=AsyncMock(return_value="Hello, traveler!")) as mock_llm:
            await agent._handle_chat("Alice", "!npc who are you?")
            mock_llm.assert_called_once()
            agent.palworld.announce.assert_called_once()
            call_args = agent.palworld.announce.call_args[0][0]
            self.assertIn("Hello, traveler!", call_args)
            self.assertIn("Pal NPC", call_args)

    async def test_non_trigger_message_ignored(self):
        agent = self._make_agent()
        with patch("agent.call_llm", new=AsyncMock()) as mock_llm:
            await agent._handle_chat("Alice", "just chatting")
            mock_llm.assert_not_called()
            agent.palworld.announce.assert_not_called()

    async def test_rate_limited_player_blocked(self):
        agent = self._make_agent(rate_limit_seconds=60)
        agent._update_rate_limit("Alice")
        with patch("agent.call_llm", new=AsyncMock()) as mock_llm:
            await agent._handle_chat("Alice", "!npc hello")
            mock_llm.assert_not_called()
            agent.palworld.announce.assert_not_called()

    async def test_llm_failure_does_not_crash(self):
        agent = self._make_agent()
        with patch("agent.call_llm", new=AsyncMock(side_effect=Exception("API unavailable"))):
            # Should not raise
            await agent._handle_chat("Alice", "!npc hello")
            agent.palworld.announce.assert_not_called()

    async def test_announce_failure_does_not_crash(self):
        agent = self._make_agent()
        agent.palworld.announce = AsyncMock(side_effect=Exception("Connection refused"))
        with patch("agent.call_llm", new=AsyncMock(return_value="response")):
            # Should not raise
            await agent._handle_chat("Alice", "!npc hello")

    async def test_long_response_truncated(self):
        agent = self._make_agent()
        long_response = "x" * 500  # exceeds max_response_length=200
        with patch("agent.call_llm", new=AsyncMock(return_value=long_response)):
            await agent._handle_chat("Alice", "!npc hello")
            call_args = agent.palworld.announce.call_args[0][0]
            # NPC name prefix + truncated response should fit within reasonable bounds
            self.assertLessEqual(len(call_args), 220)
            self.assertTrue(call_args.endswith("..."))

    async def test_trigger_only_no_query_ignored(self):
        agent = self._make_agent()
        with patch("agent.call_llm", new=AsyncMock()) as mock_llm:
            await agent._handle_chat("Alice", "!npc")
            mock_llm.assert_not_called()

    async def test_rate_limit_updates_after_successful_call(self):
        agent = self._make_agent(rate_limit_seconds=60)
        self.assertFalse(agent._is_rate_limited("Alice"))
        with patch("agent.call_llm", new=AsyncMock(return_value="hi")):
            await agent._handle_chat("Alice", "!npc hello")
        self.assertTrue(agent._is_rate_limited("Alice"))

    async def test_multiple_players_independent_rate_limits(self):
        agent = self._make_agent(rate_limit_seconds=60)
        with patch("agent.call_llm", new=AsyncMock(return_value="hi")) as mock_llm:
            await agent._handle_chat("Alice", "!npc hello")
            await agent._handle_chat("Bob", "!npc hi")
            self.assertEqual(mock_llm.call_count, 2)


if __name__ == "__main__":
    unittest.main()
