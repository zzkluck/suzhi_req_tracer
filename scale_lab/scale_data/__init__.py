"""Deterministic synthetic data generator for TraceWeave scale tests.

Only the Python standard library is used.  The generated data is synthetic and
must never be presented as real avionics requirements or certification evidence.
"""

from .generate import PROFILE, generate, main

__all__ = ["PROFILE", "generate", "main"]
