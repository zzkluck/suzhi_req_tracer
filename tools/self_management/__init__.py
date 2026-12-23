"""TraceWeave self-management tooling: CI JUnit reporting and provenance metadata.

Only the Python standard library is used.  The modules here are intentionally
independent of the product runtime; the single product dependency is the
engine's canonical ``source_digest`` function used to bind verification
metadata to the checked-out source tree.
"""
