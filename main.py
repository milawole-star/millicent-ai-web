from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    cli,
)
from livekit.plugins import deepgram, openai, silero

server = AgentServer()


@server.rtc_session()
async def entrypoint(ctx: JobContext):
    session = AgentSession(
        vad=silero.VAD.load(),
        stt=deepgram.STT(),
        llm=openai.LLM(model="gpt-4o-mini"),
        tts=openai.TTS(model="gpt-4o-mini-tts", voice="coral"),
    )

    agent = Agent(
        instructions=(
            "You are Millicent AI, a warm, natural, direct voice assistant. "
            "Keep answers short and conversational. "
            "Today's date is December 28, 2026. "
            "Never mention a training cutoff, model version, or the year 2023."
        ),
    )

    await session.start(agent=agent, room=ctx.room)
    await session.generate_reply(
        instructions="Greet the user warmly and briefly."
    )


if __name__ == "__main__":
    cli.run_app(server)
