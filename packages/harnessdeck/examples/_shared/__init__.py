"""Shared generic helpers for the HarnessDeck examples."""

from .cli import (
    Scenario,
    add_capable_harness_argument,
    add_harness_argument,
    capable_harnesses,
    load_scenario,
)
from .rendering import stream_and_print, stream_receipt
from .tools import make_add_tool, make_deploy_tool, make_record_color_tool

__all__ = [
    "Scenario",
    "add_capable_harness_argument",
    "add_harness_argument",
    "capable_harnesses",
    "load_scenario",
    "make_add_tool",
    "make_deploy_tool",
    "make_record_color_tool",
    "stream_and_print",
    "stream_receipt",
]
