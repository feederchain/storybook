import os
import subprocess
from typing import Any

import requests

from llm_base import LLMBase


class OllamaModel(LLMBase):
    def __init__(self, provider_config: dict[str, Any] | None = None):
        cfg = provider_config or {}
        self.api_url = cfg.get("api_url", "http://localhost:11434/api/generate")
        self.llm_model = cfg.get("llm_model", "llama3")
        self.temperature = cfg.get("temperature", 0.9)
        self.sd_location = os.path.expanduser(
            cfg.get("sd_location", "~/OnnxStream/src/build/sd")
        )
        self.sd_model_path = os.path.expanduser(
            cfg.get("sd_model_path", "~/sd_models/stable-diffusion-xl-turbo-1.0-onnxstream")
        )
        self.sd_steps = cfg.get("sd_steps", 3)
        self.sd_extra_args = list(cfg.get("sd_extra_args", ["--xl", "--turbo", "--rpi"]))

    def generate_text(self, persona: str, prompt: str) -> str:
        response = requests.post(
            self.api_url,
            timeout=600,
            json={
                "model": self.llm_model,
                "prompt": persona + prompt,
                "stream": False,
                "options": {
                    "temperature": self.temperature,
                },
            },
        )
        response.raise_for_status()
        data = response.json()
        return data["response"].strip()

    def get_image(self, prompt: str, image_file: str) -> None:
        cmd = [
            self.sd_location,
            *self.sd_extra_args,
            "--models-path",
            self.sd_model_path,
            "--prompt",
            prompt,
            "--steps",
            str(self.sd_steps),
            "--output",
            image_file,
        ]
        subprocess.run(cmd, check=True)
