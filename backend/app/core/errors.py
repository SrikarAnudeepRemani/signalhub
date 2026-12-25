# In simple words: Our error types. The type decides what happens next: show a message, ask the user to sign in
# again, try again later, or stop trying.

"""Error types shared by services, connectors and the HTTP layer."""


class AppError(Exception):
    """An error that maps to a clean HTTP response."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class ReauthRequired(Exception):
    """The provider rejected our credentials (revoked/expired). The user must reconnect."""


class TransientError(Exception):
    """Temporary provider/network failure. The event should be retried (Pub/Sub redelivery)."""


class PermanentError(Exception):
    """Provider returned a non-retryable error (4xx). Recorded on the connection; event is acked."""

    def __init__(self, status: int, message: str):
        super().__init__(f"{status}: {message}")
        self.status = status
        self.reason = message


class SyncTokenExpired(Exception):
    """A cursor (Google syncToken / Graph deltaLink) is no longer valid; a full resync is needed."""
