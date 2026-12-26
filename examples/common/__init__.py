"""Shared generic helpers for runnable HarnessDeck examples."""

from .harnesses import (
    DEFAULT_HARNESS,
    HARNESS_CHOICES,
    add_capable_harness_argument,
    add_harness_argument,
    capable_harnesses,
)
from .rendering import stream_and_print
from .tools import make_add_tool, make_deploy_tool, make_record_color_tool

__all__ = [
    "DEFAULT_HARNESS",
    "HARNESS_CHOICES",
    "add_capable_harness_argument",
    "add_harness_argument",
    "capable_harnesses",
    "make_add_tool",
    "make_deploy_tool",
    "make_record_color_tool",
    "stream_and_print",
]
