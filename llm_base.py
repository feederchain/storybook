from abc import ABC, abstractmethod


class TextProvider(ABC):
    @abstractmethod
    def generate_text(self, persona: str, prompt: str) -> str:
        pass


class ImageProvider(ABC):
    @abstractmethod
    def get_image(self, prompt: str, image_file: str) -> None:
        pass


class LLMBase(TextProvider, ImageProvider):
    """Combined provider implementing both text and image generation."""
