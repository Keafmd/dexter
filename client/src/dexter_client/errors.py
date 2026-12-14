from vla_client.session import KeyRefused, SessionState

__all__ = [
    "BatchEnded",
    "Cancelled",
    "KeyRefused",
    "NotReady",
    "SessionBusy",
    "SessionEnded",
    "SessionError",
    "StaleFrame",
    "TakeoverLost",
    "UserTookControl",
]


class SessionError(Exception):
    pass


class SessionBusy(SessionError):

    def __init__(self, detail: str = "a batch is running or held") -> None:
        super().__init__(f"The session is busy: {detail}. Wait for the batch, edit it or stop it first.")


class BatchEnded(SessionError):

    def __init__(self) -> None:
        super().__init__("The batch has ended. Submit a new batch.")


class Cancelled(SessionError):

    def __init__(self) -> None:
        super().__init__("The action was stopped before it ran.")


class StaleFrame(SessionError):

    def __init__(self) -> None:
        super().__init__("This frame is from an earlier session. Ask the current session for a new frame.")


class NotReady(SessionError):

    def __init__(self, state: SessionState, waited_s: float) -> None:
        self.state = state
        super().__init__(f"The session was not ready within {waited_s:g} s: {state.shown()}")


class SessionEnded(SessionError):

    def __init__(self, state: SessionState) -> None:
        self.state = state
        super().__init__(f"The session ended: {state.shown()}")


class UserTookControl(SessionEnded):
    pass


class TakeoverLost(SessionError):

    def __init__(self, cause: Exception) -> None:
        self.cause = cause
        super().__init__(f"Dexter can no longer see the user's mouse, so it stopped: {cause}")
