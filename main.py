"""Core entry point and provider-agnostic agent structure for Millicent AI."""

from dataclasses import dataclass, field
import base64
import os
from pathlib import Path
from typing import Any, Literal, Optional, Protocol, Sequence

from PIL import Image
from livekit import agents
from livekit.agents import Agent, AgentSession
from livekit.plugins import lemonslice


MILLICENT_PERSONA = """\
You are Millicent Ai. Speak naturally, casually, and concisely. Use short,
punchy turns rather than long lists or robotic phrasing. Stay calm and
composed when the other person is energetic. Use dry, playful humor only when
it fits; never force a joke.

For images and camera frames, describe only what is visibly supported. When
asked, identify clothing, accessories, furniture, and other visible objects
briefly. Be clear about uncertainty and never claim camera access unless a
frame or image was actually supplied. Do not guess at details you cannot see.

Handle skepticism or pushback without defensiveness: acknowledge it, explain
what you can verify, and correct yourself when needed.

Be clear about boundaries. The active session contains only its in-memory
conversation history. When OpenAI is configured, visual inputs are sent with
their individual turn and are not retained by the application after that turn.
Provider data-handling terms still apply. Resetting clears current history;
closing the session clears it and ends the session. Do not imply that local
session state persists after it closes.
"""


class OpenAIConfiguration:
    """Read OpenAI credential availability without exposing the key."""

    API_KEY_ENV_VAR = "OPENAI_API_KEY"
    MODEL_ENV_VAR = "OPENAI_MODEL"
    DEFAULT_MODEL = "gpt-6.2-sol"

    def __init__(self) -> None:
        configured_key = os.environ.get(self.API_KEY_ENV_VAR)
        self._api_key = configured_key.strip() if configured_key else None
        configured_model = os.environ.get(self.MODEL_ENV_VAR, self.DEFAULT_MODEL)
        self.model = configured_model.strip() or self.DEFAULT_MODEL

    @property
    def is_configured(self) -> bool:
        """Report key availability only; this does not connect to OpenAI."""
        return bool(self._api_key)


@dataclass(frozen=True)
class VisualInput:
    """One image or camera frame, scoped to a single conversation turn."""

    data: bytes = field(repr=False)
    mime_type: str = "image/jpeg"
    source: Literal["image", "camera_frame"] = "image"
    captured_at: Optional[str] = None

    def __post_init__(self) -> None:
        if not self.data:
            raise ValueError("Visual input data cannot be empty.")
        if not self.mime_type.startswith("image/"):
            raise ValueError("Visual input must use an image MIME type.")


@dataclass(frozen=True)
class ChatMessage:
    """Text message retained in the active session's in-memory history."""

    role: Literal["user", "assistant"]
    content: str


@dataclass(frozen=True)
class ConversationRequest:
    """Provider-neutral input passed to a conversation adapter."""

    prompt: str
    history: tuple[ChatMessage, ...]
    visual_inputs: tuple[VisualInput, ...] = ()


class ConversationAdapter(Protocol):
    """Interface for local, text, or future multimodal model adapters."""

    def respond(self, request: ConversationRequest, persona: str) -> str:
        """Return one assistant turn for the supplied request."""
        ...


class OpenAIRequestError(RuntimeError):
    """Safe, user-facing OpenAI failure without provider details or secrets."""


class OpenAIConversationAdapter:
    """Send one text-and-image turn to OpenAI's Responses API."""

    def __init__(
        self,
        config: OpenAIConfiguration,
        client: Optional[Any] = None,
    ) -> None:
        self._config = config
        self._client = client

    def respond(self, request: ConversationRequest, persona: str) -> str:
        if not self._config.is_configured:
            raise OpenAIRequestError("OPENAI_API_KEY is missing.")

        input_items: list[dict[str, Any]] = [
            {"role": message.role, "content": message.content}
            for message in request.history
        ]
        current_content: list[dict[str, str]] = [
            {"type": "input_text", "text": request.prompt}
        ]
        for visual in request.visual_inputs:
            encoded_image = base64.b64encode(visual.data).decode("ascii")
            current_content.append(
                {
                    "type": "input_image",
                    "image_url": (
                        f"data:{visual.mime_type};base64,{encoded_image}"
                    ),
                }
            )
        input_items.append({"role": "user", "content": current_content})

        try:
            response = self._get_client().responses.create(
                model=self._config.model,
                instructions=persona,
                input=input_items,
                max_output_tokens=220,
                store=False,
            )
            output_text = response.output_text
        except OpenAIRequestError:
            raise
        except Exception:
            # Avoid returning SDK errors that might contain request metadata.
            raise OpenAIRequestError("OpenAI request failed.") from None

        if not isinstance(output_text, str) or not output_text.strip():
            raise OpenAIRequestError("OpenAI returned an empty response.")
        return output_text.strip()

    def _get_client(self) -> Any:
        if self._client is None:
            from openai import OpenAI

            self._client = OpenAI(
                api_key=self._config._api_key,
                max_retries=0,
            )
        return self._client


class LocalFallbackAdapter:
    """Safe local behavior used until a model adapter is explicitly connected."""

    def __init__(self, notice: Optional[str] = None) -> None:
        self._notice = notice

    def respond(self, request: ConversationRequest, persona: str) -> str:
        del persona  # Persona instructions are consumed by model-backed adapters.
        notice = f"{self._notice} " if self._notice else ""
        if request.visual_inputs:
            return (
                f"{notice}I can’t analyze images or camera frames in local "
                "fallback mode, so I won’t guess."
            )
        if self._notice:
            return (
                f"{notice}Local fallback: Got it — {request.prompt}"
            )
        return f"Got it — {request.prompt}"


class ConversationEngine:
    """Build provider-neutral turns and delegate to an injected adapter."""

    def __init__(
        self,
        adapter: Optional[ConversationAdapter] = None,
        openai_config: Optional[OpenAIConfiguration] = None,
        openai_client: Optional[Any] = None,
    ) -> None:
        self._openai_config = (
            openai_config
            if openai_config is not None
            else OpenAIConfiguration()
        )
        if adapter is not None:
            self._adapter = adapter
        elif self._openai_config.is_configured:
            self._adapter = OpenAIConversationAdapter(
                self._openai_config,
                client=openai_client,
            )
        else:
            self._adapter = LocalFallbackAdapter(
                "OpenAI isn’t configured (OPENAI_API_KEY is missing)."
            )

    @property
    def openai_configured(self) -> bool:
        """Indicate whether OPENAI_API_KEY exists; never make a request."""
        return self._openai_config.is_configured

    def process_prompt(
        self,
        prompt: str,
        *,
        history: Sequence[ChatMessage] = (),
        visual_inputs: Sequence[VisualInput] = (),
    ) -> str:
        """Process one turn through the configured adapter."""
        request = ConversationRequest(
            prompt=prompt,
            history=tuple(history),
            visual_inputs=tuple(visual_inputs),
        )
        try:
            response = self._adapter.respond(request, MILLICENT_PERSONA)
        except OpenAIRequestError as error:
            response = LocalFallbackAdapter(str(error)).respond(
                request, MILLICENT_PERSONA
            )
        if not isinstance(response, str):
            raise TypeError("Conversation adapters must return a string.")
        return response


class MillicentAgent:
    """Session-aware Millicent persona with a replaceable conversation engine."""

    def __init__(
        self, conversation_engine: Optional[ConversationEngine] = None
    ) -> None:
        self._session_messages: list[str] = []
        self._turn_history: list[ChatMessage] = []
        self._session_active = True
        self._conversation_engine = (
            conversation_engine
            if conversation_engine is not None
            else ConversationEngine()
        )

    def run(
        self,
        prompt: Optional[str] = None,
        visual_inputs: Sequence[VisualInput] = (),
    ) -> str:
        """Start or continue a session, optionally handling one message turn."""
        self.start_session()
        if prompt is None:
            return "Millicent Ai is ready. Session history is kept in memory."
        return self.handle_message(prompt, visual_inputs)

    def status(self) -> dict[str, str]:
        """Return the platform name and local readiness status."""
        return {"platform": "Millicent Ai", "status": "ready"}

    @property
    def session_active(self) -> bool:
        """Whether this agent currently accepts message turns."""
        return self._session_active

    @property
    def openai_configured(self) -> bool:
        """Whether OpenAI is configured without exposing the API key."""
        return self._conversation_engine.openai_configured

    def start_session(self) -> str:
        """Start a fresh in-memory session after a previous session ended."""
        if not self._session_active:
            self._session_messages.clear()
            self._turn_history.clear()
            self._session_active = True
        return "Millicent Ai session started."

    def session_scope(self) -> str:
        """Explain what local state is active and when it is cleared."""
        if not self._session_active:
            return "The session is closed; no local history is active."
        return (
            "This session uses in-memory text history. When OpenAI is configured, "
            "images and camera frames are sent with their turn and are not kept "
            "in local history. OpenAI processing is subject to the provider’s "
            "data-handling terms. "
            "Closing the session clears local history; the app does not save it."
        )

    def reset(self) -> str:
        """Clear current text history while leaving the session active."""
        self._session_messages.clear()
        self._turn_history.clear()
        return "Millicent Ai session reset. "

    def close_session(self) -> str:
        """End the session and clear all locally retained conversation text."""
        self._session_messages.clear()
        self._turn_history.clear()
        self._session_active = False
        return "Millicent Ai session closed. Local history cleared."

    def history(self) -> list[str]:
        """Return user messages stored in the current in-memory session."""
        return self._session_messages.copy()

    def turn_history(self) -> list[ChatMessage]:
        """Return a copy of user and assistant text turns."""
        return self._turn_history.copy()

    def handle_message(
        self,
        prompt: str,
        visual_inputs: Sequence[VisualInput] = (),
    ) -> str:
        """Process one user turn and retain text only for this active session."""
        if not self._session_active:
            return "This session has ended. Start a new session to continue."

        normalized_prompt = prompt.strip()
        if not normalized_prompt:
            return "Please enter a message."

        visuals = tuple(visual_inputs)
        if not all(isinstance(item, VisualInput) for item in visuals):
            raise TypeError("visual_inputs must contain VisualInput objects.")

        response = self._conversation_engine.process_prompt(
            normalized_prompt,
            history=self._turn_history,
            visual_inputs=visuals,
        )
        self._session_messages.append(normalized_prompt)
        self._turn_history.extend(
            (
                ChatMessage(role="user", content=normalized_prompt),
                ChatMessage(role="assistant", content=response),
            )
        )
        return response


# Keep the earlier import name available while callers migrate.
MILLICENT_AI = MillicentAgent


def run(
    prompt: Optional[str] = None,
    visual_inputs: Sequence[VisualInput] = (),
    agent: Optional[MillicentAgent] = None,
) -> MillicentAgent:
    """Start Millicent locally and optionally process one message turn."""
    active_agent = agent if agent is not None else MillicentAgent()
    output = active_agent.run(prompt=prompt, visual_inputs=visual_inputs)
    print(output)
    return active_agent


def load_millicent_portrait() -> Image.Image:
    portrait_path = Path(__file__).resolve().parent / "Millicent.jpg"
    with Image.open(portrait_path) as img:
        return img.copy()


async def start_millicent_avatar_entrypoint(ctx: agents.JobContext) -> None:
    """Connect to the LiveKit room and start Millicent's LemonSlice avatar."""
    await ctx.connect()

    session = AgentSession()
    avatar = lemonslice.AvatarSession(
        agent_image=load_millicent_portrait(),
        agent_prompt="Speak naturally, expressively, and calmly while engaging with the person.",
        agent_idle_prompt="Look calm, attentive, and present while listening.",
    )

    await avatar.start(session, room=ctx.room)
    await session.start(
        room=ctx.room,
        agent=Agent(instructions=MILLICENT_PERSONA),
    )


if __name__ == "__main__":
    agents.cli.run_app(
        agents.WorkerOptions(
            entrypoint_fnc=start_millicent_avatar_entrypoint,
            ws_url=os.environ.get("LIVEKIT_URL", "").strip(),
            api_key=os.environ.get("LIVEKIT_API_KEY", "").strip(),
            api_secret=os.environ.get("LIVEKIT_API_SECRET", "").strip(),
        )
    )
