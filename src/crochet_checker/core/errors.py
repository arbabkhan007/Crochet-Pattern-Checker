"""Error hierarchy for the crochet checker.

These are the spec's ``core/errors.py`` types. They are intentionally small:
the verification engine reports failures through :class:`Finding` objects and
:class:`Status` values rather than by raising, so that a malformed pattern can
never crash the application or produce a false pass (spec §20).
"""


class CrochetCheckerError(Exception):
    """Base class for all crochet-checker errors."""


class ParseError(CrochetCheckerError):
    """Raised when pattern text cannot be parsed into structured operations."""


class UnsupportedOperationError(CrochetCheckerError):
    """Raised when an operation's mathematical effect cannot be established.

    Per spec §6, such operations must be marked unsupported/incomplete rather
    than guessed.
    """


class VerificationError(CrochetCheckerError):
    """Raised when verification cannot be completed for a non-pattern reason
    (e.g. missing input, timeout, missing evidence)."""
