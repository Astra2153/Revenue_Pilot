"""lazy.py -- load slow things the first time they are used, not at start-up."""

import threading
from importlib import import_module


class Lazy:
    """
    Stands in for an object that is slow to load. `load` runs once, on first use:

        pd = Lazy(lambda: import_module("pandas"))
        pd.DataFrame(...)   # pandas is imported here, not above

    Why: on Render's free plan (a fraction of one CPU) importing pandas,
    scikit-learn and the Gemini SDK took most of a minute, and the server could
    not answer anything until it finished. Files that use Lazy need
    `from __future__ import annotations`, so that a type hint such as
    pd.DataFrame does not count as a use.
    """

    def __init__(self, load):
        self._load = load
        self._lock = threading.Lock()

    def __getattr__(self, name):  # only called for names not set on this object
        with self._lock:
            if "_value" not in self.__dict__:
                self._value = self._load()
        return getattr(self._value, name)


def lazy_module(name: str) -> Lazy:
    return Lazy(lambda: import_module(name))
