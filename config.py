import json
import os
from typing import Any

from llm_base import LLMBase


def load_config(config_file: str) -> dict[str, Any]:
    with open(config_file, "r", encoding="utf-8") as file:
        return json.load(file)


def load_api_keys(api_keys_file: str) -> dict[str, str]:
    if not os.path.isfile(api_keys_file):
        return {}
    with open(api_keys_file, "r", encoding="utf-8") as file:
        return json.load(file)


def _resolve_api_key(
    api_keys: dict[str, str],
    key_name: str,
    env_vars: tuple[str, ...],
) -> str:
    for env_var in env_vars:
        value = os.environ.get(env_var, "").strip()
        if value:
            return value

    value = api_keys.get(key_name, "").strip()
    if value:
        return value

    env_list = " or ".join(env_vars)
    raise ValueError(
        f"Missing API key: set {env_list} in the environment or '{key_name}' in api_keys.json"
    )


def get_llm(config: dict[str, Any], api_keys: dict[str, str]) -> LLMBase:
    provider = config["llm_provider"]
    provider_config = config.get("providers", {}).get(provider, {})

    if provider == "ollama":
        from ollama_model import OllamaModel

        return OllamaModel(provider_config)
    if provider == "openai":
        from openai_model import OpenAIModel

        api_key = _resolve_api_key(api_keys, "openai_api_key", ("OPENAI_API_KEY",))
        return OpenAIModel(api_key, provider_config)
    if provider == "replicate":
        from replicate_model import ReplicateModel

        api_key = _resolve_api_key(
            api_keys,
            "replicate_api_key",
            ("REPLICATE_API_TOKEN", "REPLICATE_API_KEY"),
        )
        return ReplicateModel(api_key, provider_config)

    raise ValueError(f"Unsupported LLM provider: {provider!r}")
