"""Errors shown to the user without a traceback."""


class GuardgapError(Exception):
    pass


class TargetError(GuardgapError):
    """The target could not be loaded, or does not contain the requested rule."""


class BaselineError(GuardgapError):
    """The suite does not pass on the unmodified agent, so results would mean nothing."""
