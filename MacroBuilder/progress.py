"""Cooperative progress callbacks, with no Qt dependency for scripts."""
from contextvars import ContextVar
from contextlib import contextmanager

_callback=ContextVar("macro_callback",default=None)


@contextmanager
def watching(callback):
    token=_callback.set(callback)
    try:
        yield
    finally:
        _callback.reset(token)


def report(title,done,total):
    callback=_callback.get()
    if callback:
        callback(title,done,total)
