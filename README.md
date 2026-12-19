# storybook

A Raspberry Pi program that uses generative text and image models to create and navigate an ongoing illustrated fantasy storybook on an Inky Impression e-ink display.

Forked from [tvldz/storybook](https://github.com/tvldz/storybook).

![Storybook example](examples/storybook.png)

## Changes from upstream

- **Continuous story persistence:** Saves generated pages to `book1/storybook.json` (configurable via `book_dir` in `config.json`) along with rendered page images (`page_N.png`), feeding previous pages back into the prompt so the story picks up where it left off. Rename `book1` or change `book_dir` to start a new book.
- **Button navigation:** Uses the Inky Impression side buttons instead of a fixed timer loop:
  - **A** — Next page (or generate a new page if already on the last page)
  - **B** — Stop the program cleanly
  - **C** — Unused
  - **D** — Previous page
- **Pluggable model providers:** Supports local **Ollama + OnnxStream**, **OpenAI**, and **Replicate** via `config.json`. Works on a Pi 4 as well when offloading generation to OpenAI or Replicate.

## Hardware

- [Raspberry Pi 5 8GB](https://www.raspberrypi.com/products/raspberry-pi-5/) (or Pi 4 when using a cloud provider like OpenAI or Replicate)
- [Inky Impression 5.7"](https://shop.pimoroni.com/products/inky-impression-5-7) (code can be adjusted for other resolutions)
- MicroSD card (32GB+ recommended if running local models)

## Setup

1. Flash Raspberry Pi OS, boot, update packages, and enable I2C and SPI via `sudo raspi-config`.
2. Clone the repo and create a virtual environment:
   ```bash
   git clone https://github.com/feederchain/storybook.git
   cd storybook
   python3 -m venv .venv
   source .venv/bin/activate
   ```
3. Install dependencies for the Raspberry Pi plus whichever provider(s) you plan to use:
   ```bash
   # Base + Raspberry Pi display/buttons (Inky + gpiozero + lgpio)
   pip install -e ".[pi]"

   # Optional cloud providers (install only what you use)
   pip install -e ".[pi,openai]"
   pip install -e ".[pi,replicate]"
   # Or everything:
   pip install -e ".[all]"
   ```
   *(If you run into Inky compatibility issues on Pi 5, check [pimoroni/inky](https://github.com/pimoroni/inky).)*
4. Configure your chosen provider:
   - **Replicate** (`"llm_provider": "replicate"`): set `REPLICATE_API_TOKEN` in your environment, or copy `api_keys.example.json` to `api_keys.json` and fill in `replicate_api_key`.
   - **OpenAI** (`"llm_provider": "openai"`): set `OPENAI_API_KEY` in your environment, or fill in `openai_api_key` in `api_keys.json`.
   - **Ollama + OnnxStream** (`"llm_provider": "ollama"`):
     - [Install Ollama](https://ollama.com/download/linux) and pull a model (e.g. `ollama pull llama3` or `ollama pull gemma:7b`).
     - [Build/install XNNPACK and OnnxStream](https://github.com/vitoplantamura/OnnxStream#how-to-build-the-stable-diffusion-example-on-linuxmacwindowstermux) and download a Stable Diffusion model such as [Stable Diffusion XL Turbo 1.0](https://github.com/vitoplantamura/OnnxStream#stable-diffusion-xl-turbo-10).
     - Update `providers.ollama` paths/model settings in `config.json` to match your Pi.
5. Run it:
   ```bash
   ./storybook.sh
   # or:
   python main.py
   ```

## Configuration

All prompts, fonts, book directory, and per-provider model settings live in `config.json`.
API keys can be provided via environment variables (`OPENAI_API_KEY`, `REPLICATE_API_TOKEN`) or a gitignored `api_keys.json` copied from `api_keys.example.json`.

## Ideas / Future Work

- Non-Pi / desktop display mode so the app can be run and tested without an Inky e-ink screen
- Story theme/character randomization to increase variety across books
- Multi-book switching using button **C**
