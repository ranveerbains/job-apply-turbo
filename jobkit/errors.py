"""Exceptions and exit codes shared by every command.

Exit codes: 0 ok/pass, 1 check failed or blocked, 2 usage or config error,
3 environment problem (missing dependency, tracker open elsewhere),
4 a human or the browser is needed.
"""

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_USAGE = 2
EXIT_ENV = 3
EXIT_HUMAN = 4


class JobkitError(Exception):
    exit_code = EXIT_FAIL


class CheckFailed(JobkitError):
    exit_code = EXIT_FAIL


class ConfigError(JobkitError):
    exit_code = EXIT_USAGE


class EnvError(JobkitError):
    exit_code = EXIT_ENV


class NeedsHuman(JobkitError):
    exit_code = EXIT_HUMAN


class SourceError(JobkitError):
    """A job source failed. Sweeps catch this, record it and carry on."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status
