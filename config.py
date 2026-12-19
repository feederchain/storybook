import importlib.util
import json
import os
import re
from typing import Any

from llm_base import ImageProvider, LLMBase, TextProvider

LOCAL_CONFIG_FILENAME = "config.local.json"
LOCAL_PROVIDERS_DIR = "local_providers"
_VALID_PLUGIN_NAME = re.compile(r"^[A-Za-z0-9_]+$")


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_config(config_file: str, local_override_file: str | None = None) -> dict[str, Any]:
    with open(config_file, "r", encoding="utf-8") as file:
        config = json.load(file)

    if local_override_file is None:
        config_dir = os.path.dirname(os.path.abspath(config_file))
        candidate = os.path.join(config_dir, LOCAL_CONFIG_FILENAME)
        if os.path.abspath(config_file) != os.path.abspath(candidate):
            local_override_file = candidate

    if local_override_file and os.path.isfile(local_override_file):
        with open(local_override_file, "r", encoding="utf-8") as file:
            local_config = json.load(file)
        config = _deep_merge(config, local_config)

    return config


def load_api_keys(api_keys_file: str) -> dict[str, str]:
    if not os.path.isfile(api_keys_file):
        return {}
    with open(api_keys_file, "r", encoding="utf-8") as file:
        return json.load(file)


def _resolve_api_key(
    api_keys: dict[str, str],
    key_name: str,
    env_vars: tuple[str, ...],
    provider_config: dict[str, Any] | None = None,
    required: bool = True,
) -> str:
    for env_var in env_vars:
        value = os.environ.get(env_var, "").strip()
        if value:
            return value

    value = api_keys.get(key_name, "").strip()
    if value:
        return value

    if provider_config:
        value = str(provider_config.get("api_key", "")).strip()
        if value:
            return value

    if not required:
        return ""

    env_list = " or ".join(env_vars)
    raise ValueError(
        f"Missing API key: set {env_list} in the environment or '{key_name}' in api_keys.json"
    )


def _load_local_provider(
    plugin_name: str,
    provider_config: dict[str, Any],
    api_keys: dict[str, str],
) -> Any:
    if not _VALID_PLUGIN_NAME.match(plugin_name):
        raise ValueError(f"Invalid local provider name: {plugin_name!r}")

    project_dir = os.path.dirname(os.path.abspath(__file__))
    plugin_path = os.path.join(project_dir, LOCAL_PROVIDERS_DIR, f"{plugin_name}.py")
    if not os.path.isfile(plugin_path):
        raise FileNotFoundError(
            f"Local provider '{plugin_name}' not found at {plugin_path}"
        )

    spec = importlib.util.spec_from_file_location(
        f"storybook_local_{plugin_name}", plugin_path
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load local provider from {plugin_path}")

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    factory = getattr(module, "create_provider", None)
    if not callable(factory):
        raise AttributeError(
            f"Local provider {plugin_path} must define a callable create_provider(provider_config, api_keys)"
        )
    return factory(provider_config, api_keys)


def _instantiate_provider(
    provider_name: str,
    config: dict[str, Any],
    api_keys: dict[str, str],
) -> Any:
    providers_cfg = config.get("providers", {})

    if provider_name.startswith("local:"):
        plugin_name = provider_name.split(":", 1)[1]
        provider_config = providers_cfg.get(plugin_name) or providers_cfg.get(provider_name, {})
        return _load_local_provider(plugin_name, provider_config, api_keys)

    provider_config = providers_cfg.get(provider_name, {})

    if provider_name == "ollama":
        from ollama_model import OllamaModel

        return OllamaModel(provider_config)
    if provider_name == "openai":
        from openai_model import OpenAIModel

        api_key = _resolve_api_key(
            api_keys, "openai_api_key", ("OPENAI_API_KEY",), provider_config
        )
        return OpenAIModel(api_key, provider_config)
    if provider_name == "replicate":
        from replicate_model import ReplicateModel

        api_key = _resolve_api_key(
            api_keys,
            "replicate_api_key",
            ("REPLICATE_API_TOKEN", "REPLICATE_API_KEY"),
            provider_config,
        )
        return ReplicateModel(api_key, provider_config)
    if provider_name == "litellm":
        from litellm_model import LiteLLMModel

        api_key = _resolve_api_key(
            api_keys,
            "litellm_api_key",
            ("LITELLM_API_KEY",),
            provider_config,
            required=False,
        )
        return LiteLLMModel(api_key, provider_config)

    raise ValueError(f"Unsupported provider: {provider_name!r}")


def get_text_provider(config: dict[str, Any], api_keys: dict[str, str]) -> TextProvider:
    name = config.get("text_provider") or config.get("llm_provider")
    if not name:
        raise ValueError("Config must specify 'text_provider' or 'llm_provider'")
    provider = _instantiate_provider(name, config, api_keys)
    if not isinstance(provider, TextProvider):
        raise TypeError(f"Provider {name!r} does not implement TextProvider")
    return provider


def get_image_provider(config: dict[str, Any], api_keys: dict[str, str]) -> ImageProvider:
    name = config.get("image_provider") or config.get("llm_provider")
    if not name:
        raise ValueError("Config must specify 'image_provider' or 'llm_provider'")
    provider = _instantiate_provider(name, config, api_keys)
    if not isinstance(provider, ImageProvider):
        raise TypeError(f"Provider {name!r} does not implement ImageProvider")
    return provider


def get_providers(
    config: dict[str, Any], api_keys: dict[str, str]
) -> tuple[TextProvider, ImageProvider]:
    text_name = config.get("text_provider") or config.get("llm_provider")
    image_name = config.get("image_provider") or config.get("llm_provider")
    if not text_name or not image_name:
        raise ValueError(
            "Config must specify 'llm_provider' or both 'text_provider' and 'image_provider'"
        )

    if text_name == image_name:
        provider = _instantiate_provider(text_name, config, api_keys)
        if not isinstance(provider, TextProvider) or not isinstance(provider, ImageProvider):
            raise TypeError(
                f"Provider {text_name!r} must implement both TextProvider and ImageProvider"
            )
        return provider, provider

    return get_text_provider(config, api_keys), get_image_provider(config, api_keys)


def get_llm(config: dict[str, Any], api_keys: dict[str, str]) -> LLMBase:
    """Backwards-compatible factory for combined text+image providers."""
    name = config.get("llm_provider") or config.get("text_provider")
    if not name:
        raise ValueError("Config must specify 'llm_provider'")
    provider = _instantiate_provider(name, config, api_keys)
    if not isinstance(provider, LLMBase):
        raise TypeError(f"Provider {name!r} does not implement LLMBase")
    return provider
