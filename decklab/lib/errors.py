"""Shared lightweight error and limit primitives for Deck Lab libraries."""

MAX_QTY = 99


class ApiError(Exception):
    """HTTP-shaped error raised by fetch/import helpers."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message
