"""Deterministic fake Claude Agent SDK for offline adapter tests."""

from .sdk import build_fake_claude_sdk
from .state import FakeClaudeState

__all__ = ["FakeClaudeState", "build_fake_claude_sdk"]
