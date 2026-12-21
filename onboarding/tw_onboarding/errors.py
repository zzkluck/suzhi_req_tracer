"""Typed, user-facing errors for the onboarding generator."""


class OnboardingError(Exception):
    """An expected input/usage failure; the CLI maps it to a non-zero exit."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"[{self.code}] {self.message}"
