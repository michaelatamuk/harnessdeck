"""``DeliveryMode`` enumeration."""

from enum import StrEnum


class DeliveryMode(StrEnum):
    """How an input should be delivered to a running harness."""

    AUTO = "auto"
    STEER = "steer"
    FOLLOW_UP = "follow_up"
