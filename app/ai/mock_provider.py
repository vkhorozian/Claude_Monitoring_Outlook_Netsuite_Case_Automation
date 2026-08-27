"""Mock AI provider for testing without real API calls."""

from __future__ import annotations

import json

from app.ai.provider import AIProvider, AIProviderError, AIProviderFatalError, AIResponse

# A complete, valid mock response
MOCK_VALID_RESPONSE = {
    "summary": "Customer reports that camera 24 is offline and needs a technician dispatched.",
    "customer": "ACME Corporation",
    "customer_email": "facilities@acme.example.com",
    "issue_description": "Camera 24 is offline. The customer reports no video feed since this morning.",
    "tasks_already_performed": "- Checked NVR status\n- Rebooted camera remotely",
    "priority": "high",
    "technician_required": True,
    "location": "Main entrance, Building A",
    "required_action": "Dispatch technician to inspect and restore camera 24.",
    "category": "Hardware",
    "case_type": "Incident",
    "contact_name": "John Smith",
    "contact_phone": "555-0100",
    "requested_date": None,
    "requested_time": None,
    "confidence": 0.92,
    "needs_human_review": False,
}


class MockAIProvider(AIProvider):
    """
    Configurable mock provider for tests.

    Behavior is controlled by the `mode` parameter:
        'success'         - returns MOCK_VALID_RESPONSE
        'low_confidence'  - returns valid response with confidence=0.4 and needs_human_review=True
        'invalid_json'    - returns text that is not valid JSON
        'missing_fields'  - returns JSON missing required fields
        'transient_error' - raises AIProviderError (retryable)
        'fatal_error'     - raises AIProviderFatalError (not retryable)
        'null_fields'     - returns valid JSON with many null fields and low confidence
    """

    def __init__(self, mode: str = "success") -> None:
        self.mode = mode
        self.call_count = 0

    @property
    def provider_name(self) -> str:
        return "mock"

    def analyze(self, system_prompt: str, user_prompt: str) -> AIResponse:
        self.call_count += 1

        if self.mode == "success":
            return AIResponse(
                text=json.dumps(MOCK_VALID_RESPONSE),
                model="mock-model",
                input_tokens=100,
                output_tokens=200,
            )

        if self.mode == "low_confidence":
            data = dict(MOCK_VALID_RESPONSE)
            data["confidence"] = 0.4
            data["needs_human_review"] = True
            data["customer"] = None
            return AIResponse(text=json.dumps(data), model="mock-model", input_tokens=80, output_tokens=150)

        if self.mode == "invalid_json":
            return AIResponse(text="This is not valid JSON at all!", model="mock-model")

        if self.mode == "missing_fields":
            data = {"summary": "Something happened", "priority": "normal"}
            return AIResponse(text=json.dumps(data), model="mock-model")

        if self.mode == "transient_error":
            raise AIProviderError("Simulated transient network error")

        if self.mode == "fatal_error":
            raise AIProviderFatalError("Simulated fatal API error (bad key)")

        if self.mode == "null_fields":
            data = {
                "summary": "Email received but content is unclear.",
                "customer": None,
                "customer_email": None,
                "issue_description": None,
                "tasks_already_performed": None,
                "priority": "unknown",
                "technician_required": None,
                "location": None,
                "required_action": None,
                "category": None,
                "case_type": None,
                "contact_name": None,
                "contact_phone": None,
                "requested_date": None,
                "requested_time": None,
                "confidence": 0.2,
                "needs_human_review": True,
            }
            return AIResponse(text=json.dumps(data), model="mock-model", input_tokens=50, output_tokens=100)

        raise ValueError(f"Unknown mock mode: {self.mode!r}")
