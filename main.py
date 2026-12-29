import logging
import os

from livekit import agents
from livekit.agents import Agent, AgentSession, RoomInputOptions
from livekit.plugins import cartesia, deepgram, openai, silero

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

    await session.start(
        room=ctx.room,
        agent=MillicentAgent(),
        room_input_options=RoomInputOptions(),
    )


if __name__ == "__main__":
    logger.info("Millicent AI is ready. Session history is kept in memory.")
    agents.cli.run_app(agents.WorkerOptions(entrypoint_fnc=entrypoint))
