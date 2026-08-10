import json
import logging

import requests
from django.conf import settings

logger = logging.getLogger(__name__)


class OllamaServiceError(Exception):
    """Raised when the local Ollama service cannot produce a usable result."""


class OllamaClient:
    def __init__(self):
        self.base_url = settings.OLLAMA_BASE_URL
        self.model = settings.OLLAMA_MODEL
        self.timeout = settings.OLLAMA_TIMEOUT
        self.think = settings.OLLAMA_THINK

    def health(self):
        try:
            version_response = requests.get(
                f"{self.base_url}/api/version",
                timeout=10,
            )
            version_response.raise_for_status()
            tags_response = requests.get(
                f"{self.base_url}/api/tags",
                timeout=10,
            )
            tags_response.raise_for_status()
        except requests.RequestException as exc:
            raise OllamaServiceError("Ollama is not reachable.") from exc

        models = [
            item.get("name") or item.get("model")
            for item in tags_response.json().get("models", [])
        ]
        return {
            "version": version_response.json().get("version"),
            "configured_model": self.model,
            "available_models": models,
            "model_available": self.model in models,
        }

    def chat(self, messages, response_schema=None):
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "think": self.think,
            "keep_alive": "5m",
            "options": {
                "temperature": 0,
            },
        }
        if response_schema is not None:
            payload["format"] = response_schema

        try:
            response = requests.post(
                f"{self.base_url}/api/chat",
                json=payload,
                timeout=self.timeout,
            )
            response.raise_for_status()
            data = response.json()
        except requests.Timeout as exc:
            raise OllamaServiceError(
                f"Ollama did not respond within {self.timeout} seconds."
            ) from exc
        except (requests.RequestException, ValueError) as exc:
            logger.exception("Ollama request failed")
            raise OllamaServiceError("Ollama request failed.") from exc

        message = data.get("message") or {}
        content = str(message.get("content") or "").strip()
        # Some thinking-capable local models (including Qwen3-VL through
        # Ollama) place schema-constrained JSON in `thinking` even when
        # `think` is false. Only use it for structured responses; free-form
        # hidden reasoning must never be returned to application users.
        if not content and response_schema is not None:
            content = str(message.get("thinking") or "").strip()
        if not content:
            raise OllamaServiceError("Ollama returned an empty response.")
        return content

    def chat_json(self, messages, response_schema):
        content = self.chat(messages, response_schema=response_schema)
        try:
            return json.loads(content)
        except json.JSONDecodeError as exc:
            logger.warning("Ollama returned invalid JSON: %s", content[:500])
            raise OllamaServiceError("Ollama returned an invalid structured response.") from exc
