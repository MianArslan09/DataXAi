"""Controlled errors of the Validation Engine. Messages never contain raw values (N5)."""

from .codes import FailureCode, RefusalCode


class ValidationEngineError(Exception):
    """Base class for every controlled Validation Engine error."""


class ValidationRefused(ValidationEngineError):
    """A request refused before any run exists (SRS §8.4). Nothing was written."""

    def __init__(self, code: RefusalCode, message: str):
        self.code = RefusalCode(code)
        super().__init__(f"{self.code.value}: {message}")


class RunOwnershipLost(ValidationEngineError):
    """The run is no longer RUNNING under this claim token, so the write was refused."""

    def __init__(self, run_id):
        self.run_id = run_id
        super().__init__(
            f"Validation run {run_id} is no longer running under this claim; nothing was written."
        )


class RunFailed(ValidationEngineError):
    """The run was set FAILED with a controlled code (SRS §8.4)."""

    def __init__(self, run_id, code: FailureCode):
        self.run_id = run_id
        self.code = FailureCode(code)
        super().__init__(f"Validation run {run_id} failed: {self.code.value}")
