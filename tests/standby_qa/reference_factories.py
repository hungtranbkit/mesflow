"""Importable factories for subprocess fault tests (reference + mutants)."""
from .model import ReferenceLocalStore


def reference(path, clock=None, **kw):
    return ReferenceLocalStore(path, **({'clock': clock} if clock else {}), **kw)


def mutant_ack_before_commit(path, clock=None):
    return reference(path, clock, mutants={'ack_before_commit'})


def mutant_swallow_write_error(path, clock=None):
    return reference(path, clock, mutants={'swallow_write_error'})
