import json
import os
import re
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

_SAFE_PAGE_IMAGE = re.compile(r"^page_\d+\.png$")

_HTML_PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Storybook</title>
  <style>
    :root {
      color-scheme: light dark;
      --bg: #1e1d1b;
      --panel: #2a2825;
      --fg: #f3efe8;
      --muted: #b6afa3;
      --accent: #d9a05b;
      --border: #3d3a35;
      --err-bg: #4a2323;
      --err-fg: #ffd6d6;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      min-height: 100vh;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      gap: 16px;
      padding: 20px;
      background: var(--bg);
      color: var(--fg);
      font-family: system-ui, -apple-system, sans-serif;
    }
    .stage {
      position: relative;
      width: min(448px, calc(100vw - 32px));
      aspect-ratio: 448 / 600;
      background: #fff;
      border-radius: 6px;
      overflow: hidden;
      box-shadow: 0 12px 36px rgba(0, 0, 0, 0.45);
      display: flex;
      align-items: center;
      justify-content: center;
    }
    .stage img {
      width: 100%;
      height: 100%;
      object-fit: contain;
      display: block;
    }
    .empty {
      color: #444;
      padding: 24px;
      text-align: center;
      line-height: 1.5;
    }
    .overlay {
      position: absolute;
      inset: 0;
      background: rgba(20, 19, 17, 0.72);
      color: #fff;
      display: none;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      gap: 12px;
      font-size: 15px;
    }
    .overlay.visible { display: flex; }
    .spinner {
      width: 28px;
      height: 28px;
      border: 3px solid rgba(255, 255, 255, 0.25);
      border-top-color: var(--accent);
      border-radius: 50%;
      animation: spin 0.9s linear infinite;
    }
    @keyframes spin { to { transform: rotate(360deg); } }
    .controls {
      display: flex;
      align-items: center;
      gap: 12px;
      background: var(--panel);
      border: 1px solid var(--border);
      padding: 10px 14px;
      border-radius: 8px;
    }
    button {
      background: #3a3732;
      color: var(--fg);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 8px 14px;
      font-size: 14px;
      cursor: pointer;
    }
    button:hover:not(:disabled) { border-color: var(--accent); }
    button:disabled { opacity: 0.45; cursor: not-allowed; }
    button.primary {
      background: var(--accent);
      color: #1c1915;
      border-color: transparent;
      font-weight: 600;
    }
    .counter {
      min-width: 110px;
      text-align: center;
      font-size: 14px;
      color: var(--muted);
    }
    .error {
      display: none;
      max-width: 448px;
      padding: 10px 14px;
      border-radius: 6px;
      background: var(--err-bg);
      color: var(--err-fg);
      font-size: 13px;
      word-break: break-word;
    }
    .error.visible { display: block; }
    .hint {
      font-size: 12px;
      color: var(--muted);
    }
  </style>
</head>
<body>
  <div class="stage">
    <img id="page-img" alt="Storybook page" style="display:none">
    <div id="empty" class="empty">No pages yet.<br>Click <strong>Generate First Page</strong> to start the story.</div>
    <div id="overlay" class="overlay">
      <div class="spinner"></div>
      <div>Generating page&hellip;</div>
    </div>
  </div>

  <div id="error" class="error"></div>

  <div class="controls">
    <button id="prev-btn" type="button">&larr; Prev</button>
    <div id="counter" class="counter">No pages</div>
    <button id="next-btn" type="button" class="primary">Generate First Page</button>
  </div>
  <div class="hint">Tip: use &larr; / &rarr; arrow keys to navigate or generate.</div>

  <script>
    const imgEl = document.getElementById("page-img");
    const emptyEl = document.getElementById("empty");
    const overlayEl = document.getElementById("overlay");
    const errorEl = document.getElementById("error");
    const prevBtn = document.getElementById("prev-btn");
    const nextBtn = document.getElementById("next-btn");
    const counterEl = document.getElementById("counter");

    let pollTimer = null;
    let lastState = null;

    function render(state) {
      lastState = state;
      const busy = Boolean(state.generating);

      overlayEl.classList.toggle("visible", busy);
      prevBtn.disabled = busy || state.current_page <= 1;
      nextBtn.disabled = busy;

      if (state.max_page === 0) {
        counterEl.textContent = "No pages";
        nextBtn.textContent = "Generate First Page";
        nextBtn.classList.add("primary");
      } else {
        counterEl.textContent = `Page ${state.current_page} of ${state.max_page}`;
        const atEnd = state.current_page >= state.max_page;
        nextBtn.textContent = atEnd ? "Generate Next Page" : "Next \u2192";
        nextBtn.classList.toggle("primary", atEnd);
      }

      if (state.image_url) {
        imgEl.src = state.image_url;
        imgEl.alt = state.text || `Page ${state.current_page}`;
        imgEl.style.display = "block";
        emptyEl.style.display = "none";
      } else {
        imgEl.style.display = "none";
        emptyEl.style.display = "block";
      }

      if (state.error) {
        errorEl.textContent = state.error;
        errorEl.classList.add("visible");
      } else {
        errorEl.textContent = "";
        errorEl.classList.remove("visible");
      }

      if (busy && !pollTimer) {
        pollTimer = setInterval(fetchState, 1500);
      } else if (!busy && pollTimer) {
        clearInterval(pollTimer);
        pollTimer = null;
      }
    }

    async function fetchState() {
      try {
        const res = await fetch("/api/state", { cache: "no-store" });
        if (res.ok) render(await res.json());
      } catch (err) {
        console.error(err);
      }
    }

    async function postAction(path) {
      if (lastState && lastState.generating) return;
      try {
        const res = await fetch(path, { method: "POST" });
        render(await res.json());
      } catch (err) {
        errorEl.textContent = String(err);
        errorEl.classList.add("visible");
      }
    }

    prevBtn.addEventListener("click", () => postAction("/api/prev"));
    nextBtn.addEventListener("click", () => postAction("/api/next"));
    document.addEventListener("keydown", (event) => {
      if (event.key === "ArrowLeft") postAction("/api/prev");
      if (event.key === "ArrowRight") postAction("/api/next");
    });

    fetchState();
  </script>
</body>
</html>
"""


class WebViewerController:
    """Thread-safe state coordinator between HTTP handlers and StorybookApp."""

    def __init__(self, app: Any):
        self.app = app
        self._lock = threading.Lock()
        self._generating = False
        self._error: str | None = None

    def state(self) -> dict[str, Any]:
        with self._lock:
            current = self.app.current_page
            max_page = self.app.max_page
            generating = self._generating
            error = self._error

        image_url: str | None = None
        if current > 0:
            path = self.app.page_image_path(current)
            if os.path.isfile(path):
                mtime = int(os.path.getmtime(path))
                image_url = f"/pages/page_{current}.png?v={mtime}"

        return {
            "current_page": current,
            "max_page": max_page,
            "generating": generating,
            "error": error,
            "image_url": image_url,
            "text": self.app.get_page_text(current),
        }

    def prev_page(self) -> tuple[int, dict[str, Any]]:
        with self._lock:
            if self._generating:
                return HTTPStatus.CONFLICT, self._state_unlocked()
            self._error = None
            self.app.prev_page()
        return HTTPStatus.OK, self.state()

    def next_or_generate(self) -> tuple[int, dict[str, Any]]:
        with self._lock:
            if self._generating:
                return HTTPStatus.ACCEPTED, self._state_unlocked()
            self._error = None
            if self.app.current_page < self.app.max_page and self.app.current_page >= 1:
                self.app.current_page += 1
                self.app.load_page(self.app.current_page)
                return HTTPStatus.OK, self._state_unlocked()

            self._generating = True
            worker = threading.Thread(target=self._run_generation, daemon=True)
            worker.start()
            return HTTPStatus.ACCEPTED, self._state_unlocked()

    def _state_unlocked(self) -> dict[str, Any]:
        current = self.app.current_page
        image_url: str | None = None
        if current > 0:
            path = self.app.page_image_path(current)
            if os.path.isfile(path):
                mtime = int(os.path.getmtime(path))
                image_url = f"/pages/page_{current}.png?v={mtime}"
        return {
            "current_page": current,
            "max_page": self.app.max_page,
            "generating": self._generating,
            "error": self._error,
            "image_url": image_url,
            "text": self.app.get_page_text(current),
        }

    def _run_generation(self) -> None:
        error_msg: str | None = None
        try:
            self.app.generate_page()
        except Exception as exc:
            error_msg = f"Generation failed: {exc}"
            print(error_msg)
        finally:
            with self._lock:
                self._generating = False
                self._error = error_msg


def create_server(app: Any, host: str = "127.0.0.1", port: int = 8080) -> ThreadingHTTPServer:
    controller = WebViewerController(app)

    class StorybookHandler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            path = urlparse(self.path).path

            if path == "/":
                body = _HTML_PAGE.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if path == "/api/state":
                self._send_json(HTTPStatus.OK, controller.state())
                return

            if path.startswith("/pages/"):
                filename = path[len("/pages/"):]
                if not _SAFE_PAGE_IMAGE.match(filename):
                    self.send_error(HTTPStatus.BAD_REQUEST, "Invalid page image name")
                    return
                file_path = os.path.join(app.book_dir, filename)
                if not os.path.isfile(file_path):
                    self.send_error(HTTPStatus.NOT_FOUND, "Page image not found")
                    return
                with open(file_path, "rb") as file:
                    data = file.read()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "image/png")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            self.send_error(HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            if path == "/api/prev":
                status, payload = controller.prev_page()
                self._send_json(status, payload)
                return
            if path == "/api/next":
                status, payload = controller.next_or_generate()
                self._send_json(status, payload)
                return
            self.send_error(HTTPStatus.NOT_FOUND)

        def log_message(self, format: str, *args: Any) -> None:
            # Keep terminal logs focused on generation/navigation events.
            return

    return ThreadingHTTPServer((host, port), StorybookHandler)


def run_web_viewer(app: Any, host: str = "127.0.0.1", port: int = 8080) -> None:
    server = create_server(app, host=host, port=port)
    actual_port = server.server_address[1]
    print(f"Storybook web viewer running at http://{host}:{actual_port} (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping web viewer.")
    finally:
        server.server_close()
