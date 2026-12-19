#!/usr/bin/env python3

"""
Generate and display illustrated storybook pages on a Raspberry Pi (Inky Impression)
or on any computer via the built-in lightweight web viewer / CLI.
"""

import argparse
import json
import os
import signal
import threading
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from config import get_providers, load_api_keys, load_config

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


class DisplayBackend:
    """Minimal display interface for showing rendered storybook canvases."""

    def show(self, canvas: Image.Image) -> None:
        pass


class InkyDisplay(DisplayBackend):
    def __init__(self, inky_display: Any):
        self._display = inky_display

    def show(self, canvas: Image.Image) -> None:
        rotated = canvas.rotate(90, expand=True)
        self._display.set_image(rotated)
        self._display.show()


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


def save_storybook(
    file_path: str,
    story: list[dict[str, Any]],
    text: str,
    image_prompt: str | None = None,
) -> int:
    next_page_number = get_max_page(story) + 1
    entry: dict[str, Any] = {"page_number": next_page_number, "text": text}
    if image_prompt:
        entry["image_prompt"] = image_prompt
    updated_story = [*story, entry]

    with open(file_path, "w", encoding="utf-8") as file:
        json.dump(updated_story, file, indent=4)

    return next_page_number


def convert(data: list[dict[str, Any]]) -> str:
    """Convert storybook JSON entries into prompt context text."""
    return "".join(f"Page {entry['page_number']}: {entry['text']}\n" for entry in data)


def build_image_prompt(
    text_provider: Any,
    config: dict[str, Any],
    story: list[dict[str, Any]],
    generated_text: str,
) -> str:
    """Turn the latest story page (with prior context) into a pure visual prompt."""
    system_prompt = str(config.get("IMAGE_PROMPT_SYSTEM", "")).strip()
    if not system_prompt:
        legacy_prefix = str(config.get("IMAGE_PROMPT", "")).strip()
        return f"{legacy_prefix} {generated_text}".strip()

    style = str(config.get("IMAGE_STYLE", "")).strip()
    context_lines: list[str] = []
    for entry in story:
        context_lines.append(f"Page {entry['page_number']}: {entry['text']}")
        prior_scene = str(entry.get("image_prompt", "")).strip()
        if style and prior_scene.startswith(style):
            prior_scene = prior_scene[len(style):].strip()
        if prior_scene:
            context_lines.append(f"Visual {entry['page_number']}: {prior_scene}")

    next_page = get_max_page(story) + 1
    context_lines.append(f"Latest page (Page {next_page}): {generated_text}")

    user_instruction = str(
        config.get(
            "IMAGE_PROMPT_USER",
            "Write the visual scene description for the latest page above.",
        )
    ).strip()
    scene_request = "\n".join(context_lines) + "\n\n" + user_instruction

    scene = text_provider.generate_text(system_prompt, scene_request)
    scene = " ".join(scene.split()).strip("\"'")

    return f"{style} {scene}".strip() if style else scene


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
    def __init__(
        self,
        display: DisplayBackend | Any | None = None,
        config_file: str = CONFIG_FILE,
        keys_file: str = KEYS_FILE,
    ):
        if display is None:
            self.display: DisplayBackend = DisplayBackend()
        elif isinstance(display, DisplayBackend):
            self.display = display
        else:
            self.display = InkyDisplay(display)

        self.config_file = config_file
        self.keys_file = keys_file
        self.button_lock = threading.Lock()
        self.stop_event = threading.Event()
        self.current_page = 0
        self.max_page = 0

        config = load_config(self.config_file)
        self.book_dir = config.get("book_dir", DEFAULT_BOOK_DIR)
        self.storybook_path = os.path.join(self.book_dir, "storybook.json")

    def page_image_path(self, page: int) -> str:
        return os.path.join(self.book_dir, f"page_{page}.png")

    def get_page_text(self, page: int) -> str:
        if page <= 0:
            return ""
        for entry in load_storybook(self.storybook_path):
            if entry.get("page_number") == page:
                return str(entry.get("text", ""))
        return ""

    def load_page(self, page: int) -> None:
        image_path = self.page_image_path(page)
        print(image_path)
        with Image.open(image_path) as canvas:
            self.display.show(canvas.copy())

    def generate_page(self) -> tuple[int, str, str]:
        os.makedirs(self.book_dir, exist_ok=True)
        config = load_config(self.config_file)
        api_keys = load_api_keys(self.keys_file)
        text_provider, image_provider = get_providers(config, api_keys)

        persona = config["PERSONA"]
        story_prompt = config.get("STORY_PROMPT", "Here is the story so far:\n")
        font_file = config["FONT_FILE"]
        font_size = config["FONT_SIZE"]

        story = load_storybook(self.storybook_path)
        if not story:
            page_instruction = config.get("FIRST_PAGE_PROMPT") or config["LLM_PROMPT"].format("first")
            prompt = page_instruction
        else:
            page_instruction = config.get("NEXT_PAGE_PROMPT") or config["LLM_PROMPT"].format("next")
            prompt = f"{story_prompt}{convert(story)}\n{page_instruction}"

        generated_text = text_provider.generate_text(persona, prompt).replace("\n\n", "\n").strip()
        print(f"text: {generated_text}")

        final_image_prompt = build_image_prompt(text_provider, config, story, generated_text)
        print(f"image_prompt: {final_image_prompt}")

        next_page = get_max_page(story) + 1
        page_name = f"page_{next_page}"
        temp_image = os.path.join(self.book_dir, f"{page_name}_image.png")
        output_image = self.page_image_path(next_page)

        image_provider.get_image(final_image_prompt, temp_image)
        canvas = render_page(temp_image, generated_text, font_file, font_size, output_image)

        self.current_page = save_storybook(
            self.storybook_path, story, generated_text, image_prompt=final_image_prompt
        )
        self.max_page = self.current_page
        self.display.show(canvas)
        return self.current_page, generated_text, output_image

    def next_page(self) -> bool:
        """Advance to the next page, or generate a new page if at the end.

        Returns True if a new page was generated, False if an existing page was loaded.
        """
        if self.current_page >= self.max_page:
            self.generate_page()
            return True
        if self.current_page >= 1:
            self.current_page += 1
            self.load_page(self.current_page)
        return False

    def prev_page(self) -> bool:
        """Move to the previous page if available. Returns True if the page changed."""
        if self.current_page > 1:
            self.current_page -= 1
            self.load_page(self.current_page)
            return True
        return False

    def handle_button(self, pin: Any) -> None:
        if not self.button_lock.acquire(blocking=False):
            return

        try:
            label = LABELS[BUTTONS.index(pin.pin.number)]
            print(f"Button press detected on pin: {pin.pin.number} label: {label}")
            if label == "A":
                self.next_page()
            elif label == "B":
                self.stop_event.set()
            elif label == "C":
                pass
            elif label == "D":
                self.prev_page()
        finally:
            self.button_lock.release()

    def start(self) -> None:
        os.makedirs(self.book_dir, exist_ok=True)
        story = load_storybook(self.storybook_path)
        self.max_page = get_max_page(story)
        self.current_page = self.max_page
        if self.current_page > 0 and os.path.isfile(self.page_image_path(self.current_page)):
            self.load_page(self.current_page)


def _try_init_pi_hardware() -> tuple[Any, Any] | None:
    try:
        from gpiozero import Button
        from inky.auto import auto

        return auto(), Button
    except Exception:
        return None


def _run_pi_mode(config_file: str, keys_file: str, hardware: tuple[Any, Any] | None = None) -> None:
    if hardware is None:
        from gpiozero import Button
        from inky.auto import auto

        display = auto()
    else:
        display, Button = hardware

    app = StorybookApp(InkyDisplay(display), config_file=config_file, keys_file=keys_file)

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


def _run_web_mode(config_file: str, keys_file: str, host: str, port: int) -> None:
    from web_viewer import run_web_viewer

    app = StorybookApp(DisplayBackend(), config_file=config_file, keys_file=keys_file)
    app.start()
    run_web_viewer(app, host=host, port=port)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate and browse illustrated storybook pages."
    )
    parser.add_argument(
        "--mode",
        choices=("auto", "pi", "web"),
        default="auto",
        help="Display mode: 'auto' uses Inky/GPIO on a Pi and falls back to 'web' elsewhere.",
    )
    parser.add_argument(
        "--generate",
        action="store_true",
        help="Generate a single new page, save it to disk, and exit.",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host interface for web mode (default: 127.0.0.1).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8080,
        help="Port for web mode (default: 8080).",
    )
    parser.add_argument(
        "--config",
        default=CONFIG_FILE,
        help=f"Path to config JSON file (default: {CONFIG_FILE}).",
    )
    parser.add_argument(
        "--keys",
        default=KEYS_FILE,
        help=f"Path to API keys JSON file (default: {KEYS_FILE}).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)

    if args.generate:
        app = StorybookApp(DisplayBackend(), config_file=args.config, keys_file=args.keys)
        app.start()
        page_num, _text, output_path = app.generate_page()
        print(f"Saved page {page_num} to {output_path}")
        return

    if args.mode == "web":
        _run_web_mode(args.config, args.keys, host=args.host, port=args.port)
        return

    if args.mode == "pi":
        _run_pi_mode(args.config, args.keys)
        return

    hardware = _try_init_pi_hardware()
    if hardware is not None:
        _run_pi_mode(args.config, args.keys, hardware=hardware)
    else:
        print("Inky display / GPIO not detected; starting lightweight web viewer.")
        _run_web_mode(args.config, args.keys, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
