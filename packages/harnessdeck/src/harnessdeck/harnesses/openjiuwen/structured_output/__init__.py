"""Structured-output support for the openJiuwen adapter."""

from .capture import OpenJiuwenStructuredOutputCapture
from .rail import make_structured_output_rail
from .tool import make_structured_output_tool

__all__ = [
    "OpenJiuwenStructuredOutputCapture",
    "make_structured_output_rail",
    "make_structured_output_tool",
]
