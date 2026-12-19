import base64
from typing import Any

import requests

from llm_base import LLMBase


class LiteLLMModel(LLMBase):
    """OpenAI-compatible provider targeting a LiteLLM proxy."""

    def __init__(
        self,
        api_key: str = "",
        provider_config: dict[str, Any] | None = None,
    ):
        cfg = provider_config or {}
        base_url = cfg.get("base_url", "http://localhost:4000").rstrip("/")
        self.api_base = base_url if base_url.endswith("/v1") else f"{base_url}/v1"
        self.api_key = api_key
        self.llm_model = cfg.get("model") or cfg.get("llm_model", "gpt-4o-mini")
        self.temperature = cfg.get("temperature", 0.9)
        self.max_tokens = cfg.get("max_tokens")
        self.timeout = cfg.get("timeout", 120)
        self.image_model = cfg.get("image_model", "")
        self.image_size = cfg.get("image_size", "1024x1024")

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def generate_text(self, persona: str, prompt: str) -> str:
        payload: dict[str, Any] = {
            "model": self.llm_model,
            "messages": [
                {"role": "system", "content": persona},
                {"role": "user", "content": prompt},
            ],
            "temperature": self.temperature,
        }
        if self.max_tokens is not None:
            payload["max_tokens"] = self.max_tokens

        response = requests.post(
            f"{self.api_base}/chat/completions",
            headers=self._headers(),
            json=payload,
            timeout=self.timeout,
        )
        response.raise_for_status()
        data = response.json()
        content = data["choices"][0]["message"].get("content") or ""
        return content.strip()

    def get_image(self, prompt: str, image_file: str) -> None:
        if not self.image_model:
            raise ValueError(
                "LiteLLM image generation requires 'image_model' in providers.litellm config"
            )

        response = requests.post(
            f"{self.api_base}/images/generations",
            headers=self._headers(),
            json={
                "model": self.image_model,
                "prompt": prompt,
                "size": self.image_size,
                "n": 1,
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        data = response.json()["data"][0]

        if data.get("b64_json"):
            with open(image_file, "wb") as file:
                file.write(base64.b64decode(data["b64_json"]))
            return

        image_url = data.get("url")
        if not image_url:
            raise RuntimeError("LiteLLM image response contained neither URL nor image data")

        img_response = requests.get(image_url, timeout=60)
        img_response.raise_for_status()
        with open(image_file, "wb") as file:
            file.write(img_response.content)
