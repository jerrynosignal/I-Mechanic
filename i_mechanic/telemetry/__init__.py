"""Telemetry layer: the data model and adapters that turn sim exports into sessions.

The contract that makes the whole architecture work (audit §5):

* ``telemetry.adapters`` never computes statistics — it only produces a
  :class:`~i_mechanic.telemetry.model.TelemetrySession`.
* ``analysis`` never opens a file and never knows a sim name — it only consumes a
  ``TelemetrySession``.
* Every channel crosses the boundary with a declared unit, a source name for
  provenance, and a quality flag.
"""
