from collections.abc import Iterable
from typing import Any

import replicate
import requests

from llm_base import LLMBase


class ReplicateModel(LLMBase):
    def __init__(self, api_key: str, provider_config: dict[str, Any] | None = None):
        cfg = provider_config or {}
        self.client = replicate.Client(api_token=api_key)
        self.llm_model = cfg.get("llm_model", "meta/meta-llama-3.1-405b-instruct")
        self.image_model = cfg.get("image_model", "black-forest-labs/flux-pro")
        self.temperature = cfg.get("temperature", 0.9)
        self.max_tokens = cfg.get("max_tokens", 1024)
        self.aspect_ratio = cfg.get("aspect_ratio", "1:1")
        self.output_format = cfg.get("output_format", "png")
        self.safety_tolerance = cfg.get("safety_tolerance", 5)
        self.output_quality = cfg.get("output_quality", 100)

    def generate_text(self, persona: str, prompt: str) -> str:
        text_input = {
            "max_tokens": self.max_tokens,
            "min_tokens": 0,
            "temperature": self.temperature,
            "system_prompt": persona,
            "prompt": prompt,
        }

        output = self.client.run(self.llm_model, input=text_input)

        if isinstance(output, str):
            return output.strip()
        if isinstance(output, Iterable):
            return "".join(str(chunk) for chunk in output).strip()
        return str(output).strip()

    def get_image(self, prompt: str, image_file: str) -> None:
        image_input = {
            "num_outputs": 1,
            "aspect_ratio": self.aspect_ratio,
            "output_format": self.output_format,
            "safety_tolerance": self.safety_tolerance,
            "output_quality": self.output_quality,
            "prompt": prompt,
        }

        output = self.client.run(self.image_model, input=image_input)

        item = output
        if isinstance(output, (list, tuple)):
            item = output[0]
        elif isinstance(output, Iterable) and not isinstance(output, (str, bytes)) and not hasattr(output, "read"):
            item = next(iter(output))

        if hasattr(item, "read"):
            with open(image_file, "wb") as file:
                file.write(item.read())
            return

        image_url = str(item)
        img_response = requests.get(image_url, timeout=60)
        img_response.raise_for_status()
        with open(image_file, "wb") as file:
            file.write(img_response.content)
