import logging
import os

from livekit import agents
from livekit.agents import Agent, AgentSession, RoomInputOptions
from livekit.plugins import cartesia, deepgram, lemonslice, openai, silero

logger = logging.getLogger("millicent-ai")


class MillicentAgent(Agent):
    def __init__(self) -> None:
        super().__init__(
            instructions=(
                "You are Millicent, a calm, warm, patient voice assistant. "
                "Speak slowly and clearly in short, natural sentences."
            )
        )


async def entrypoint(ctx: agents.JobContext) -> None:
    await ctx.connect()

    session = AgentSession(
        vad=silero.VAD.load(),
        stt=deepgram.STT(),
        llm=openai.LLM(model=os.getenv("OPENAI_MODEL", "gpt-4o-mini")),
        tts=cartesia.TTS(voice=os.getenv("CARTESIA_VOICE_ID", "")),
    )

    avatar_kwargs = {}
    agent_id = os.getenv("LEMONSLICE_AGENT_ID", "").strip()
    image_url = os.getenv("LEMONSLICE_IMAGE_URL", "").strip()
    if agent_id:
        avatar_kwargs["agent_id"] = agent_id
    elif image_url:
        avatar_kwargs["agent_image_url"] = image_url

    avatar = lemonslice.AvatarSession(**avatar_kwargs)
    await avatar.start(session, room=ctx.room)

    await session.start(
        room=ctx.room,
        agent=MillicentAgent(),
        room_input_options=RoomInputOptions(),
    )


if __name__ == "__main__":
    logger.info("Millicent AI is ready. Session history is kept in memory.")
    agents.cli.run_app(agents.WorkerOptions(entrypoint_fnc=entrypoint))
