#!/usr/bin/env python3

"""
Generate and display illustrated storybook pages on a Raspberry Pi with an Inky Impression display.
"""

import json
import os
import signal
import threading
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from config import get_llm, load_api_keys, load_config

DISPLAY_RESOLUTION = (448, 600)
IMAGE_SIZE = (448, 448)
TEXT_MARGIN_X = 7
TEXT_START_Y = 450

DEFAULT_BOOK_DIR = "book1"
CONFIG_FILE = "config.json"
KEYS_FILE = "api_keys.json"

# GPIO pins for each button on the Inky Impression (from top to bottom)
BUTTONS = [5, 6, 16, 24]
LABELS = ["A", "B", "C", "D"]


def _measure_text_width(text: str, font: ImageFont.ImageFont) -> float:
    bbox = font.getbbox(text)
    return bbox[2] - bbox[0]


def wrap_text(text: str, font: ImageFont.ImageFont, max_width: int) -> str:
    """Wrap text to fit within max_width pixels using the given font."""
    wrapped_lines: list[str] = []

    for paragraph in text.split("\n"):
        words = paragraph.split()
        if not words:
            wrapped_lines.append("")
            continue

        current_line = ""
        for word in words:
            candidate = f"{current_line} {word}".strip()
            if _measure_text_width(candidate, font) <= max_width:
                current_line = candidate
                continue

            if current_line:
                wrapped_lines.append(current_line)
                current_line = ""

            # If a single word is wider than max_width, break it by character.
            if _measure_text_width(word, font) > max_width:
                chunk = ""
                for char in word:
                    if chunk and _measure_text_width(chunk + char, font) > max_width:
                        wrapped_lines.append(chunk)
                        chunk = char
                    else:
                        chunk += char
                current_line = chunk
            else:
                current_line = word

        if current_line:
            wrapped_lines.append(current_line)

    return "\n".join(wrapped_lines).strip()


def load_storybook(file_path: str) -> list[dict[str, Any]]:
    if not os.path.isfile(file_path):
        return []
    with open(file_path, "r", encoding="utf-8") as file:
        try:
            data = json.load(file)
        except json.JSONDecodeError:
            return []
    return data if isinstance(data, list) else []


def get_max_page(story: list[dict[str, Any]]) -> int:
    return max((entry["page_number"] for entry in story), default=0)


def save_storybook(file_path: str, story: list[dict[str, Any]], text: str) -> int:
    next_page_number = get_max_page(story) + 1
    updated_story = [*story, {"page_number": next_page_number, "text": text}]

    with open(file_path, "w", encoding="utf-8") as file:
        json.dump(updated_story, file, indent=4)

    return next_page_number


def convert(data: list[dict[str, Any]]) -> str:
    """Convert storybook JSON entries into prompt context text."""
    return "".join(f"Page {entry['page_number']}: {entry['text']}\n" for entry in data)


def render_page(
    image_path: str,
    text: str,
    font_file: str,
    font_size: int,
    output_path: str,
) -> Image.Image:
    """Compose an illustration and wrapped caption into a storybook page image."""
    canvas = Image.new(mode="RGB", size=DISPLAY_RESOLUTION, color="white")
    with Image.open(image_path) as illustration:
        resized = illustration.convert("RGB").resize(IMAGE_SIZE, Image.Resampling.LANCZOS)
        canvas.paste(resized, (0, 0))

    draw = ImageDraw.Draw(canvas)
    font = ImageFont.truetype(font_file, font_size)
    max_text_width = DISPLAY_RESOLUTION[0] - (2 * TEXT_MARGIN_X)
    wrapped = wrap_text(text, font, max_text_width)
    draw.text((TEXT_MARGIN_X, TEXT_START_Y), wrapped, font=font, fill=(0, 0, 0))

    canvas.save(output_path)
    return canvas


class StorybookApp:
    def __init__(self, display: Any, config_file: str = CONFIG_FILE, keys_file: str = KEYS_FILE):
        self.display = display
        self.config_file = config_file
        self.keys_file = keys_file
        self.button_lock = threading.Lock()
        self.stop_event = threading.Event()
        self.current_page = 0
        self.max_page = 0

        config = load_config(self.config_file)
        self.book_dir = config.get("book_dir", DEFAULT_BOOK_DIR)
        self.storybook_path = os.path.join(self.book_dir, "storybook.json")

    def _show_canvas(self, canvas: Image.Image) -> None:
        rotated = canvas.rotate(90, expand=True)
        self.display.set_image(rotated)
        self.display.show()

    def load_page(self, page: int) -> None:
        image_path = os.path.join(self.book_dir, f"page_{page}.png")
        print(image_path)
        with Image.open(image_path) as canvas:
            self._show_canvas(canvas.copy())

    def generate_page(self) -> None:
        config = load_config(self.config_file)
        api_keys = load_api_keys(self.keys_file)
        llm = get_llm(config, api_keys)

        persona = config["PERSONA"]
        llm_prompt = config["LLM_PROMPT"]
        story_prompt = config["STORY_PROMPT"]
        image_prompt = config["IMAGE_PROMPT"]
        font_file = config["FONT_FILE"]
        font_size = config["FONT_SIZE"]

        story = load_storybook(self.storybook_path)
        page_type = "first" if not story else "next"
        prefix = story_prompt if story else ""
        prompt = prefix + convert(story) + llm_prompt.format(page_type)

        generated_text = llm.generate_text(persona, prompt).replace("\n\n", "\n").strip()
        print(f"text: {generated_text}")

        next_page = get_max_page(story) + 1
        page_name = f"page_{next_page}"
        temp_image = os.path.join(self.book_dir, f"{page_name}_image.png")
        output_image = os.path.join(self.book_dir, f"{page_name}.png")

        llm.get_image(f'{image_prompt}"{generated_text}"', temp_image)
        canvas = render_page(temp_image, generated_text, font_file, font_size, output_image)

        self.current_page = save_storybook(self.storybook_path, story, generated_text)
        self.max_page = self.current_page
        self._show_canvas(canvas)

    def handle_button(self, pin: Any) -> None:
        if not self.button_lock.acquire(blocking=False):
            return

        try:
            label = LABELS[BUTTONS.index(pin.pin.number)]
            print(f"Button press detected on pin: {pin.pin.number} label: {label}")
            if label == "A":
                if self.current_page >= self.max_page:
                    self.generate_page()
                elif self.current_page >= 1:
                    self.current_page += 1
                    self.load_page(self.current_page)
            elif label == "B":
                self.stop_event.set()
            elif label == "C":
                pass
            elif label == "D":
                if self.current_page > 1:
                    self.current_page -= 1
                    self.load_page(self.current_page)
        finally:
            self.button_lock.release()

    def start(self) -> None:
        os.makedirs(self.book_dir, exist_ok=True)
        story = load_storybook(self.storybook_path)
        self.max_page = get_max_page(story)
        self.current_page = self.max_page
        if self.current_page > 0:
            self.load_page(self.current_page)


def main() -> None:
    from gpiozero import Button
    from inky.auto import auto

    display = auto()
    app = StorybookApp(display)

    buttons: list[Any] = []
    for pin in BUTTONS:
        button = Button(pin=pin, pull_up=True, bounce_time=0.250)
        button.when_pressed = app.handle_button
        buttons.append(button)

    def _request_stop(_signum: int, _frame: Any) -> None:
        app.stop_event.set()

    signal.signal(signal.SIGINT, _request_stop)
    signal.signal(signal.SIGTERM, _request_stop)

    try:
        app.start()
        app.stop_event.wait()
    finally:
        for button in buttons:
            button.close()


if __name__ == "__main__":
    main()
