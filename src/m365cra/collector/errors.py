class CollectorError(Exception):
    """Base class for collector failures."""


class GrantMissing(CollectorError):
    """The customer admin has not granted Sites.Selected read on this site."""


class Throttled(CollectorError):
    """The source kept throttling after the retry budget was used."""


class AdapterUnavailable(CollectorError):
    """An optional adapter was requested but its dependencies are missing."""
