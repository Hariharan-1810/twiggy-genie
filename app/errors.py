"""Errors that are safe to show. The message tells a person or an AI what to do next."""


class NotFound(Exception):
    """The thing asked for doesn't exist, or belongs to someone else."""


class Refused(Exception):
    """A rule says no."""
