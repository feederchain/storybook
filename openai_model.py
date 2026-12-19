import base64
from typing import Any

import requests
from openai import OpenAI

from llm_base import LLMBase


class OpenAIModel(LLMBase):
    def __init__(self, api_key: str, provider_config: dict[str, Any] | None = None):
        cfg = provider_config or {}
        self.client = OpenAI(api_key=api_key)
        self.llm_model = cfg.get("llm_model", "gpt-4o")
        self.image_model = cfg.get("image_model", "dall-e-3")
        self.image_size = cfg.get("image_size", "1024x1024")
        self.image_quality = cfg.get("image_quality", "standard")

    def generate_text(self, persona: str, prompt: str) -> str:
        response = self.client.chat.completions.create(
            model=self.llm_model,
            messages=[
                {"role": "system", "content": persona},
                {"role": "user", "content": prompt},
            ],
        )
        content = response.choices[0].message.content or ""
        return content.strip()

    def get_image(self, prompt: str, image_file: str) -> None:
        response = self.client.images.generate(
            model=self.image_model,
            prompt=prompt,
            size=self.image_size,
            quality=self.image_quality,
            n=1,
        )

        image_data = response.data[0]
        if getattr(image_data, "b64_json", None):
            with open(image_file, "wb") as file:
                file.write(base64.b64decode(image_data.b64_json))
            return

        image_url = image_data.url
        if not image_url:
            raise RuntimeError("OpenAI image response contained neither URL nor image data")

        img_response = requests.get(image_url, timeout=60)
        img_response.raise_for_status()
        with open(image_file, "wb") as file:
            file.write(img_response.content)
