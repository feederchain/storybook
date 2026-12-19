# storybook

A Python program that uses generative text and image models to create and navigate an ongoing illustrated fantasy storybook on a Raspberry Pi + Inky Impression e-ink display — or on any computer via its built-in lightweight web viewer or CLI.

Forked from [tvldz/storybook](https://github.com/tvldz/storybook).

> [!WARNING]
> **Breaking changes:** This repo is no longer backwards-compatible with older `config.json` layouts or upstream `tvldz/storybook`. Config files now live in a gitignored `config.json` copied from `config.example.json` and require separate `text_provider` and `image_provider` fields, `FIRST_PAGE_PROMPT` / `NEXT_PAGE_PROMPT`, and `IMAGE_STYLE` / `IMAGE_PROMPT_SYSTEM` / `IMAGE_PROMPT_USER`. If upgrading from an older version, recreate `config.json` from `config.example.json`.

![Storybook example](examples/storybook.png)

## Changes from upstream

- **Continuous story persistence:** Saves generated pages to `book1/storybook.json` (configurable via `book_dir` in `config.json`) along with rendered page images (`page_N.png`), feeding previous pages back into the prompt so the story picks up where it left off. Rename `book1` or change `book_dir` to start a new book.
- **Button navigation (Pi):** Uses the Inky Impression side buttons instead of a fixed timer loop:
  - **A** — Next page (or generate a new page if already on the last page)
  - **B** — Stop the program cleanly
  - **C** — Unused
  - **D** — Previous page
- **Non-Pi / desktop mode:** Runs without Inky or GPIO hardware via a zero-dependency local web viewer (`--mode web`, or automatic fallback when no Inky display is detected) and a one-shot `--generate` CLI flag.
- **Pluggable text & image providers:** Supports **Ollama + OnnxStream**, **OpenAI**, **Replicate**, **LiteLLM** (OpenAI-compatible proxy), and untracked **local provider plugins**. Text and image backends are configured independently via `text_provider` and `image_provider`.
- **Two-step visual prompting:** Uses the text LLM as an art director to convert each story page (with prior page context) into a pure visual scene description for consistent characters and varied framing without unwanted caption text in the artwork.

## Hardware (Optional)

- [Raspberry Pi 5 8GB](https://www.raspberrypi.com/products/raspberry-pi-5/) (or Pi 4 when offloading generation to a cloud/LAN service)
- [Inky Impression 5.7"](https://shop.pimoroni.com/products/inky-impression-5-7) (code can be adjusted for other resolutions)
- MicroSD card (32GB+ recommended if running local models)

## Setup

1. Clone the repo and create a virtual environment:
   ```bash
   git clone https://github.com/feederchain/storybook.git
   cd storybook
   python3 -m venv .venv
   source .venv/bin/activate
   ```
2. Install only the dependencies you need:
   ```bash
   # Non-Pi / desktop (web viewer + CLI; works with LiteLLM, Ollama, or local plugins)
   pip install -e .

   # Raspberry Pi display/buttons (Inky + gpiozero + lgpio; enable I2C & SPI via raspi-config)
   pip install -e ".[pi]"

   # Optional cloud provider SDKs
   pip install -e ".[openai]"
   pip install -e ".[replicate]"
   # Combine extras as needed, e.g. pip install -e ".[pi,openai]" or ".[all]"
   ```
   *(If you run into Inky compatibility issues on Pi 5, check [pimoroni/inky](https://github.com/pimoroni/inky).)*
3. Copy `config.example.json` to `config.json` (gitignored) and set `text_provider` and `image_provider`:
   - **LiteLLM** (`"litellm"`): set `providers.litellm.base_url` and `model` in `config.json`, and set `LITELLM_API_KEY` or `litellm_api_key` in `api_keys.json`.
   - **Replicate** (`"replicate"`): set `REPLICATE_API_TOKEN` in your environment, or copy `api_keys.example.json` to `api_keys.json` and fill in `replicate_api_key`.
   - **OpenAI** (`"openai"`): set `OPENAI_API_KEY` in your environment, or fill in `openai_api_key` in `api_keys.json`.
   - **Ollama + OnnxStream** (`"ollama"`):
     - [Install Ollama](https://ollama.com/download/linux) and pull a model (e.g. `ollama pull llama3` or `ollama pull gemma:7b`).
     - [Build/install XNNPACK and OnnxStream](https://github.com/vitoplantamura/OnnxStream#how-to-build-the-stable-diffusion-example-on-linuxmacwindowstermux) and download a Stable Diffusion model such as [Stable Diffusion XL Turbo 1.0](https://github.com/vitoplantamura/OnnxStream#stable-diffusion-xl-turbo-10).
     - Update `providers.ollama` paths/model settings in `config.json`.

## Usage

```bash
# Auto mode: uses Inky/GPIO on a Pi, falls back to the local web viewer elsewhere
python main.py

# Explicitly run the local web viewer (default http://127.0.0.1:8080)
python main.py --mode web --host 127.0.0.1 --port 8080

# Generate and save a single page from the CLI and exit
python main.py --generate

# Explicitly require Raspberry Pi Inky/GPIO mode
python main.py --mode pi
```

On a Pi, `./storybook.sh` activates `.venv` and runs `main.py` (passing through any CLI flags).

## Configuration & Local Plugins

- **Config (`config.json`, gitignored):** Copy `config.example.json` to `config.json` to customize `text_provider`, `image_provider`, prompts (`PERSONA`, `STORY_PROMPT`, `FIRST_PAGE_PROMPT`, `NEXT_PAGE_PROMPT`, `IMAGE_STYLE`, `IMAGE_PROMPT_SYSTEM`, `IMAGE_PROMPT_USER`), fonts, `book_dir`, and per-provider settings.
- **API keys (`api_keys.json`, gitignored):** Resolved from environment variables (`OPENAI_API_KEY`, `REPLICATE_API_TOKEN`, `LITELLM_API_KEY`) before falling back to `api_keys.json` (template in `api_keys.example.json`).
- **Custom local providers (`local_providers/`, gitignored):** Set `"text_provider": "local:<name>"` or `"image_provider": "local:<name>"` to dynamically load `local_providers/<name>.py`. The module should define `create_provider(provider_config, api_keys)` returning a `TextProvider` and/or `ImageProvider` subclass from `llm_base.py`, with its config under `providers.<name>`.

## Ideas / Future Work

- Story theme/character randomization to increase variety across books
- Multi-book switching using button **C** (and in the web viewer)
