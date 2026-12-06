"""Small, privacy-conscious HTTP preview for the Millicent agent."""

import base64
import binascii
from dataclasses import dataclass
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import secrets
import threading
import time
from typing import Callable, Optional
from urllib.parse import urlsplit

from main import MillicentAgent, VisualInput


MAX_REQUEST_BYTES = 6 * 1024 * 1024
MAX_IMAGE_BYTES = 4 * 1024 * 1024
SESSION_TTL_SECONDS = 60 * 60
SESSION_COOKIE_NAME = "millicent_session"


PAGE = r"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="theme-color" content="#f3f2ed">
  <title>Millicent AI</title>
  <style>
    :root {
      color-scheme: light;
      --ink: #1e302c;
      --muted: #6a7772;
      --paper: #f3f2ed;
      --surface: #fffefa;
      --line: #dce1da;
      --green: #285a4d;
      --green-dark: #1b4037;
      --coral: #cb775c;
      --shadow: 0 24px 70px rgba(33, 53, 46, .09);
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      min-height: 100vh;
      background:
        radial-gradient(circle at 12% 8%, rgba(203,119,92,.10), transparent 28rem),
        var(--paper);
      color: var(--ink);
      font: 15px/1.5 ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }
    button, textarea, input { font: inherit; }
    .shell { width: min(920px, calc(100% - 32px)); margin: 42px auto; }
    .topbar {
      display: flex; align-items: center; justify-content: space-between;
      gap: 16px; margin: 0 0 18px;
    }
    .brand { display: flex; align-items: center; gap: 13px; }
    .mark {
      width: 42px; height: 42px; display: grid; place-items: center;
      color: #fff; background: var(--green); border-radius: 14px;
      font-family: Georgia, serif; font-size: 23px; font-weight: 700;
      box-shadow: 0 8px 22px rgba(40,90,77,.2);
    }
    .brand-name { margin: 0; font: 600 21px/1 Georgia, "Times New Roman", serif; letter-spacing: -.4px; }
    .brand-subtitle { margin: 5px 0 0; color: var(--muted); font-size: 12px; letter-spacing: .06em; text-transform: uppercase; }
    .status {
      display: inline-flex; align-items: center; gap: 8px; padding: 8px 12px;
      border: 1px solid var(--line); border-radius: 999px; background: rgba(255,254,250,.7);
      color: var(--muted); font-size: 12px;
    }
    .status-dot { width: 7px; height: 7px; border-radius: 50%; background: #a7b3aa; }
    .status.ready .status-dot { background: #4c9a70; }
    .card {
      overflow: hidden; border: 1px solid rgba(190,199,188,.7); border-radius: 22px;
      background: var(--surface); box-shadow: var(--shadow);
    }
    .intro { padding: 28px 30px 21px; border-bottom: 1px solid var(--line); }
    .eyebrow { margin: 0 0 8px; color: var(--coral); font-size: 11px; font-weight: 700; letter-spacing: .14em; text-transform: uppercase; }
    h1 { margin: 0; font: 500 clamp(25px, 4vw, 34px)/1.1 Georgia, "Times New Roman", serif; letter-spacing: -.7px; }
    .intro-copy { max-width: 620px; margin: 11px 0 0; color: var(--muted); }
    .messages {
      display: flex; flex-direction: column; gap: 14px; min-height: 290px; max-height: 48vh;
      overflow-y: auto; padding: 25px 30px;
    }
    .message { max-width: min(78%, 620px); padding: 12px 15px; border-radius: 16px; white-space: pre-wrap; overflow-wrap: anywhere; }
    .message.assistant { align-self: flex-start; background: #eef2ed; border-bottom-left-radius: 5px; }
    .message.user { align-self: flex-end; background: var(--green); color: #fff; border-bottom-right-radius: 5px; }
    .attachment-note { display: block; margin-top: 5px; color: inherit; opacity: .72; font-size: 12px; }
    .notice { min-height: 21px; margin: 0 30px 11px; color: #9a4b39; font-size: 13px; }
    .composer { padding: 0 24px 22px; }
    .attachment-preview {
      display: flex; align-items: center; gap: 12px; margin: 0 6px 12px; padding: 9px;
      border: 1px solid var(--line); border-radius: 13px; background: #fafaf6;
    }
    .attachment-preview[hidden] { display: none; }
    .attachment-preview img { width: 58px; height: 58px; object-fit: cover; border-radius: 9px; }
    .attachment-label { flex: 1; min-width: 0; color: var(--muted); font-size: 13px; }
    .remove-image {
      border: 0; background: transparent; color: var(--green); cursor: pointer;
      padding: 8px; font-size: 13px;
    }
    .compose-row {
      display: flex; align-items: flex-end; gap: 10px; padding: 10px;
      border: 1px solid var(--line); border-radius: 17px; background: #fff;
      transition: border-color .15s, box-shadow .15s;
    }
    .compose-row:focus-within { border-color: #8caf9f; box-shadow: 0 0 0 3px rgba(40,90,77,.08); }
    textarea {
      flex: 1; min-height: 50px; max-height: 150px; resize: vertical; border: 0; outline: 0;
      padding: 12px 8px; color: var(--ink); background: transparent;
    }
    textarea::placeholder { color: #9aa59d; }
    .icon-button, .send-button, .quiet-button {
      display: inline-flex; align-items: center; justify-content: center; gap: 8px;
      border: 0; cursor: pointer; transition: background .15s, transform .15s;
    }
    .icon-button {
      width: 44px; height: 44px; flex: 0 0 44px; border-radius: 12px;
      color: var(--green); background: #edf2ee;
    }
    .icon-button:hover { background: #e1ebe3; }
    .send-button {
      min-height: 44px; padding: 0 18px; border-radius: 12px;
      color: #fff; background: var(--green); font-weight: 650;
    }
    .send-button:hover:not(:disabled) { background: var(--green-dark); transform: translateY(-1px); }
    button:disabled { opacity: .55; cursor: wait; }
    .file-input { position: absolute; width: 1px; height: 1px; opacity: 0; pointer-events: none; }
    .privacy {
      display: flex; justify-content: space-between; gap: 18px; margin: 12px 7px 0;
      color: var(--muted); font-size: 11px;
    }
    .actions { display: flex; justify-content: flex-end; gap: 8px; margin: 14px 5px 0; }
    .quiet-button { padding: 7px 10px; border-radius: 8px; color: var(--muted); background: transparent; font-size: 12px; }
    .quiet-button:hover { color: var(--ink); background: #f0f2ed; }
    @media (max-width: 600px) {
      .shell { width: min(100% - 18px, 920px); margin: 12px auto; }
      .topbar { margin: 0 4px 12px; }
      .card { border-radius: 17px; }
      .intro { padding: 22px 19px 17px; }
      .messages { min-height: 42vh; max-height: 56vh; padding: 19px; }
      .message { max-width: 90%; }
      .composer { padding: 0 12px 14px; }
      .notice { margin-inline: 18px; }
      .privacy { flex-direction: column; gap: 3px; }
      .brand-name { font-size: 19px; }
      .status { padding: 7px 9px; font-size: 11px; }
      .send-button { padding: 0 12px; }
    }
  </style>
</head>
<body>
  <main class="shell">
    <header class="topbar">
      <div class="brand">
        <div class="mark" aria-hidden="true">M</div>
        <div>
          <p class="brand-name">Millicent AI</p>
          <p class="brand-subtitle">A little clarity, a little wit</p>
        </div>
      </div>
      <div class="status" id="status-pill" role="status">
        <span class="status-dot"></span><span id="status-label">Starting…</span>
      </div>
    </header>

    <section class="card" aria-label="Millicent conversation">
      <div class="intro">
        <p class="eyebrow">Your session</p>
        <h1>What’s on your mind?</h1>
        <p class="intro-copy">Ask a question or attach a photo/frame. Millicent keeps it clear and concise.</p>
      </div>
      <div class="messages" id="messages" role="log" aria-live="polite">
        <div class="message assistant">Hi. Send me a message or a picture, and I’ll take a look.</div>
      </div>
      <p class="notice" id="notice" role="alert"></p>
      <div class="composer">
        <div class="attachment-preview" id="attachment-preview" hidden>
          <img id="preview-image" alt="Selected image preview">
          <span class="attachment-label">Attached for this turn only</span>
          <button class="remove-image" id="remove-image" type="button">Remove</button>
        </div>
        <form id="chat-form">
          <div class="compose-row">
            <label class="icon-button" for="image-input" title="Attach an image or take a frame" aria-label="Attach an image or take a frame">
              <svg width="21" height="21" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <rect x="3.5" y="4.5" width="17" height="15" rx="2.5" stroke="currentColor" stroke-width="1.7"/>
                <circle cx="9" cy="10" r="1.6" fill="currentColor"/>
                <path d="m5 17 4.3-4 3.2 2.8 2.2-2 4.3 3.7" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>
              </svg>
            </label>
            <input class="file-input" id="image-input" type="file" accept="image/png,image/jpeg,image/webp,image/gif" capture="environment">
            <textarea id="prompt" rows="1" maxlength="4000" placeholder="Write a message…" aria-label="Message"></textarea>
            <button class="send-button" id="send-button" type="submit">Send</button>
          </div>
        </form>
        <div class="privacy">
          <span>When OpenAI is configured, images are sent with this turn and aren’t saved by this app. Provider data terms apply.</span>
          <span>Enter to send · Shift+Enter for a new line</span>
        </div>
        <div class="actions">
          <button class="quiet-button" id="reset-button" type="button">Reset session</button>
          <button class="quiet-button" id="close-button" type="button">End session</button>
        </div>
      </div>
    </section>
  </main>
  <script>
    const form = document.getElementById("chat-form");
    const promptInput = document.getElementById("prompt");
    const imageInput = document.getElementById("image-input");
    const preview = document.getElementById("attachment-preview");
    const previewImage = document.getElementById("preview-image");
    const messages = document.getElementById("messages");
    const notice = document.getElementById("notice");
    const sendButton = document.getElementById("send-button");
    const statusPill = document.getElementById("status-pill");
    const statusLabel = document.getElementById("status-label");
    let pendingImageDataUrl = null;
    let sessionEnded = false;

    function addMessage(role, text, attached) {
      const bubble = document.createElement("div");
      bubble.className = `message ${role}`;
      bubble.textContent = text;
      if (attached) {
        const caption = document.createElement("span");
        caption.className = "attachment-note";
        caption.textContent = "Image sent with this turn";
        bubble.appendChild(caption);
      }
      messages.appendChild(bubble);
      messages.scrollTop = messages.scrollHeight;
    }

    function clearAttachment() {
      pendingImageDataUrl = null;
      imageInput.value = "";
      previewImage.removeAttribute("src");
      preview.hidden = true;
    }

    async function postJson(path, payload = {}) {
      const response = await fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        cache: "no-store"
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Request failed.");
      return result;
    }

    imageInput.addEventListener("change", () => {
      notice.textContent = "";
      const file = imageInput.files && imageInput.files[0];
      if (!file) return;
      if (file.size > 4 * 1024 * 1024) {
        clearAttachment();
        notice.textContent = "That image is over the 4 MB limit.";
        return;
      }
      const reader = new FileReader();
      reader.onload = () => {
        pendingImageDataUrl = String(reader.result);
        previewImage.src = pendingImageDataUrl;
        preview.hidden = false;
      };
      reader.onerror = () => {
        clearAttachment();
        notice.textContent = "I couldn’t read that image.";
      };
      reader.readAsDataURL(file);
    });

    document.getElementById("remove-image").addEventListener("click", clearAttachment);

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (sessionEnded) return;
      const prompt = promptInput.value.trim();
      if (!prompt) {
        notice.textContent = "Add a short message to go with your image.";
        promptInput.focus();
        return;
      }
      notice.textContent = "";
      const imageForThisTurn = pendingImageDataUrl;
      clearAttachment();
      addMessage("user", prompt, Boolean(imageForThisTurn));
      promptInput.value = "";
      sendButton.disabled = true;
      try {
        const result = await postJson("/api/chat", {
          prompt,
          imageDataUrl: imageForThisTurn
        });
        addMessage("assistant", result.reply, false);
      } catch (error) {
        addMessage("assistant", "I couldn’t complete that turn. Please try again.", false);
        notice.textContent = error.message;
      } finally {
        sendButton.disabled = false;
      }
    });

    promptInput.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        form.requestSubmit();
      }
    });

    document.getElementById("reset-button").addEventListener("click", async () => {
      try {
        const result = await postJson("/api/reset");
        messages.replaceChildren();
        addMessage("assistant", result.message, false);
        clearAttachment();
        notice.textContent = "";
      } catch (error) {
        notice.textContent = error.message;
      }
    });

    document.getElementById("close-button").addEventListener("click", async () => {
      try {
        await postJson("/api/close");
        clearAttachment();
        messages.replaceChildren();
        addMessage("assistant", "Session ended. Refresh the page to start a new one.", false);
        sessionEnded = true;
        promptInput.disabled = true;
        imageInput.disabled = true;
        sendButton.disabled = true;
      } catch (error) {
        notice.textContent = error.message;
      }
    });

    fetch("/api/status", { cache: "no-store" })
      .then((response) => response.json())
      .then((status) => {
        statusLabel.textContent = status.openai_configured ? "OpenAI key detected" : "Local fallback";
        statusPill.classList.add("ready");
      })
      .catch(() => {
        statusLabel.textContent = "Preview server ready";
      });
  </script>
</body>
</html>
"""


@dataclass
class _StoredSession:
    agent: MillicentAgent
    last_seen: float


class SessionStore:
    """Keep isolated, in-memory agent sessions with automatic expiration."""

    def __init__(
        self,
        agent_factory: Callable[[], MillicentAgent] = MillicentAgent,
        ttl_seconds: int = SESSION_TTL_SECONDS,
    ) -> None:
        self._agent_factory = agent_factory
        self._ttl_seconds = ttl_seconds
        self._sessions: dict[str, _StoredSession] = {}
        self._lock = threading.RLock()

    def get_or_create(
        self, session_id: Optional[str]
    ) -> tuple[str, MillicentAgent, bool]:
        now = time.monotonic()
        with self._lock:
            expired = [
                key
                for key, stored in self._sessions.items()
                if now - stored.last_seen > self._ttl_seconds
            ]
            for key in expired:
                self._sessions.pop(key).agent.close_session()

            if session_id in self._sessions:
                stored = self._sessions[session_id]
                stored.last_seen = now
                return session_id, stored.agent, False

            new_id = secrets.token_urlsafe(32)
            agent = self._agent_factory()
            self._sessions[new_id] = _StoredSession(agent, now)
            return new_id, agent, True

    def close(self, session_id: Optional[str]) -> None:
        if not session_id:
            return
        with self._lock:
            stored = self._sessions.pop(session_id, None)
        if stored is not None:
            stored.agent.close_session()


class RequestValidationError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


class MillicentRequestHandler(BaseHTTPRequestHandler):
    session_store: SessionStore

    def log_message(self, format: str, *args) -> None:
        # Request bodies may contain image data; do not log request details.
        return

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/":
             with open("index.html", "rb") as f:
             body = f.read()
            self.send_response(200)
             self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
          self.wfile.write(body)
          return
            
            
            
            
            
            
            
            
                
                PAGE.encode("utf-8"),
                "text/html; charset=utf-8",
                cookie_header=cookie,
            )
            return
        if path == "/api/status":
            agent, cookie = self._get_agent()
            self._send_json(
                200,
                {
                    **agent.status(),
                    "openai_configured": agent.openai_configured,
                    "session_scope": agent.session_scope(),
                },
                cookie_header=cookie,
            )
            return
        if path == "/favicon.ico":
            self.send_response(204)
            self._send_security_headers()
            self.end_headers()
            return
        self._send_json(404, {"error": "Not found."})

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        if path == "/api/chat":
            self._handle_chat()
        elif path == "/api/reset":
            agent, cookie = self._get_agent()
            self._send_json(200, {"message": agent.reset()}, cookie_header=cookie)
        elif path == "/api/close":
            session_id = self._cookie_session_id()
            self.session_store.close(session_id)
            self._send_json(
                200,
                {"message": "Millicent Ai session closed."},
                cookie_header=self._cookie_header("", expired=True),
            )
        else:
            self._send_json(404, {"error": "Not found."})

    def _handle_chat(self) -> None:
        try:
            payload = self._read_json()
            prompt = payload.get("prompt")
            if not isinstance(prompt, str) or not prompt.strip():
                raise RequestValidationError("Please enter a message.")
            visual_inputs = self._parse_visual_inputs(payload.get("imageDataUrl"))
        except RequestValidationError as error:
            self._send_json(error.status_code, {"error": str(error)})
            return

        agent, cookie = self._get_agent()
        try:
            reply = agent.handle_message(prompt, visual_inputs)
        except Exception:
            self._send_json(
                500,
                {"error": "The turn could not be processed. Please try again."},
                cookie_header=cookie,
            )
            return

        self._send_json(
            200,
            {"reply": reply, "session_scope": agent.session_scope()},
            cookie_header=cookie,
        )

    def _read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise RequestValidationError("Invalid request size.") from error
        if length <= 0:
            raise RequestValidationError("Request body is required.")
        if length > MAX_REQUEST_BYTES:
            raise RequestValidationError("Request is too large.", 413)
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise RequestValidationError("Invalid JSON request.") from error
        if not isinstance(payload, dict):
            raise RequestValidationError("Invalid JSON request.")
        return payload

    @staticmethod
    def _parse_visual_inputs(image_data_url) -> tuple[VisualInput, ...]:
        if image_data_url in (None, ""):
            return ()
        if not isinstance(image_data_url, str):
            raise RequestValidationError("Invalid image input.")
        try:
            header, encoded = image_data_url.split(",", 1)
            if not header.startswith("data:image/") or not header.endswith(";base64"):
                raise ValueError
            mime_type = header[5:].split(";", 1)[0].lower()
            image_data = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error):
            raise RequestValidationError("Invalid image input.") from None
        if len(image_data) > MAX_IMAGE_BYTES:
            raise RequestValidationError("Image exceeds the 4 MB limit.", 413)
        try:
            visual_input = VisualInput(
                data=image_data,
                mime_type=mime_type,
                source="image",
            )
        except ValueError:
            raise RequestValidationError("Unsupported image input.") from None
        return (visual_input,)

    def _get_agent(self) -> tuple[MillicentAgent, Optional[str]]:
        session_id, agent, is_new = self.session_store.get_or_create(
            self._cookie_session_id()
        )
        cookie = self._cookie_header(session_id) if is_new else None
        return agent, cookie

    def _cookie_session_id(self) -> Optional[str]:
        parsed = cookies.SimpleCookie()
        try:
            parsed.load(self.headers.get("Cookie", ""))
        except cookies.CookieError:
            return None
        morsel = parsed.get(SESSION_COOKIE_NAME)
        return morsel.value if morsel else None

    def _cookie_header(self, session_id: str, expired: bool = False) -> str:
        parsed = cookies.SimpleCookie()
        parsed[SESSION_COOKIE_NAME] = session_id
        morsel = parsed[SESSION_COOKIE_NAME]
        morsel["path"] = "/"
        morsel["httponly"] = True
        morsel["samesite"] = "Lax"
        if expired:
            morsel["max-age"] = "0"
            morsel["expires"] = "Thu, 01 Jan 1970 00:00:00 GMT"
        else:
            morsel["max-age"] = str(SESSION_TTL_SECONDS)
            if self.headers.get("X-Forwarded-Proto", "").split(",")[0].strip() == "https":
                morsel["secure"] = True
        return morsel.OutputString()

    def _send_json(
        self,
        status_code: int,
        payload: dict,
        cookie_header: Optional[str] = None,
    ) -> None:
        self._send_bytes(
            status_code,
            json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            "application/json; charset=utf-8",
            cookie_header=cookie_header,
        )

    def _send_bytes(
        self,
        status_code: int,
        body: bytes,
        content_type: str,
        cookie_header: Optional[str] = None,
    ) -> None:
        self.send_response(status_code)
        self._send_security_headers()
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if cookie_header:
            self.send_header("Set-Cookie", cookie_header)
        self.end_headers()
        self.wfile.write(body)

    def _send_security_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; connect-src 'self'; img-src 'self' data:; "
            "style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
            "base-uri 'none'; form-action 'self'; object-src 'none'",
        )


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def create_server(
    host: str = "0.0.0.0",
    port: int = 5000,
    session_store: Optional[SessionStore] = None,
) -> ReusableThreadingHTTPServer:
    store = session_store if session_store is not None else SessionStore()
    handler = type(
        "ConfiguredMillicentRequestHandler",
        (MillicentRequestHandler,),
        {"session_store": store},
    )
    return ReusableThreadingHTTPServer((host, port), handler)


def serve(host: str = "0.0.0.0", port: int = 5000) -> None:
    """Run the persistent HTTP server used by the Replit web preview."""
    server = create_server(host, port)
    print(f"Millicent AI preview listening on port {port}.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    serve()
