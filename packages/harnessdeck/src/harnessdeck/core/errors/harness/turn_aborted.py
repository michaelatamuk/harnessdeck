"""``TurnAborted`` error type."""

class TurnAborted(Exception):
    """Adapters raise this from a turn hook after an abort request."""

    def __init__(self, finish_reason: str = "aborted") -> None:
        super().__init__(finish_reason)
        self.finish_reason = finish_reason
