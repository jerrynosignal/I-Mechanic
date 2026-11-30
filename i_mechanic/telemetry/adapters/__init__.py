"""Sim adapters: turn a sim's export into a :class:`TelemetrySession`.

An adapter knows a sim's channel names, units, and quirks. It never computes
statistics — that is ``analysis``'s job. See ``base.py`` for the protocol and
``acc.py`` for the reference implementation.
"""
