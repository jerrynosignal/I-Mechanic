"""Structured response schemas used by AI tasks."""

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "session_summary": {"type": "string", "maxLength": 2000},
        "issues_found": {
            "type": "array",
            "maxItems": 4,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "issue": {"type": "string", "maxLength": 500},
                    "telemetry_evidence": {"type": "string", "maxLength": 800},
                },
                "required": ["issue", "telemetry_evidence"],
            },
        },
        "setup_changes": {
            "type": "array",
            "maxItems": 4,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "parameter": {"type": "string", "maxLength": 200},
                    "change_direction": {"type": "string", "maxLength": 200},
                    "magnitude_hint": {"type": "string", "maxLength": 200},
                    "addresses_symptom": {"type": "string", "maxLength": 500},
                    "telemetry_evidence": {"type": "string", "maxLength": 800},
                    "reasoning": {"type": "string", "maxLength": 800},
                    "expected_side_effects": {"type": "string", "maxLength": 500},
                    "test_next": {"type": "string", "maxLength": 500},
                },
                "required": [
                    "parameter",
                    "change_direction",
                    "magnitude_hint",
                    "addresses_symptom",
                    "telemetry_evidence",
                    "reasoning",
                    "expected_side_effects",
                    "test_next",
                ],
            },
        },
    },
    "required": ["session_summary", "issues_found", "setup_changes"],
}
