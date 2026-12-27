"""Counter-based simulation draws. See protocols/rng-v2.md."""

import re
from dataclasses import dataclass

from .plan import digest, integer, name, require


def word(seed, domain, key, index=0, retry=0):
    integer(seed, 0, 2**31 - 1)
    require(
        isinstance(domain, str) and re.fullmatch(r"[a-z][a-z0-9_.-]{0,63}", domain),
        "invalid draw domain",
    )
    require(
        isinstance(key, str) and re.fullmatch(r"[0-9a-f]{32}(?:[0-9a-f]{32})?", key),
        "expected birth or event key",
    )
    integer(index, 0, 2**64 - 1)
    integer(retry, 0, 2**32 - 1)
    return int(digest(["rng.v2", seed, domain, key, index, retry])[:16], 16)


def uniform(seed, domain, key, index=0):
    return (word(seed, domain, key, index) >> 11) * 2.0**-53


def bounded(seed, domain, key, index, bound):
    integer(bound, 1, 2**64)
    limit = 2**64 - 2**64 % bound
    for retry in range(2**32):
        x = word(seed, domain, key, index, retry)
        if x < limit:
            return x % bound
    raise ValueError("draw retry counter exhausted")


PURPOSES = frozenset(("initialization", "mutation", "simulation", "observer", "search"))


@dataclass(frozen=True)
class Stream:
    """A purpose-specific CPU stream with no advancing cursor. See protocols/rng-v1.md."""

    seed: int
    process: str
    purpose: str

    def __post_init__(self):
        integer(self.seed, 0, 2**31 - 1)
        name(self.process)
        require(isinstance(self.purpose, str) and self.purpose in PURPOSES, "unknown RNG purpose")

    def _address(self, tick, site, slot):
        integer(tick, 0, 2**64 - 1)
        if isinstance(site, str):
            name(site)
        else:
            integer(site, 0, 2**64 - 1)
        integer(slot, 0, 2**32 - 1)
        key = digest(["address.v1", self.process, tick, site, slot])
        return self.seed, "stream." + self.purpose, key

    def word(self, tick, site, index=0, *, slot=0, retry=0):
        return word(*self._address(tick, site, slot), index, retry)

    def uniform(self, tick, site, index=0, *, slot=0):
        return uniform(*self._address(tick, site, slot), index)

    def bounded(self, tick, site, index, bound, *, slot=0):
        return bounded(*self._address(tick, site, slot), index, bound)
