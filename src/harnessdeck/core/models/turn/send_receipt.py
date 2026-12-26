"""``SendReceipt`` value object."""

from dataclasses import dataclass

from ...enums.operations.delivery_mode import DeliveryMode


@dataclass(frozen=True, slots=True)
class SendReceipt:
    """Acknowledgement that an input was accepted, not that its turn finished."""

    message_id: str
    turn_id: str
    accepted_mode: DeliveryMode
