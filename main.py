from pathlib import Path
from PIL import Image
from livekit.agents import Agent, AgentServer, AgentSession, JobContext, cli
from livekit.plugins import cartesia, deepgram, lemonslice, openai, silero

server = AgentServer()


@server.rtc_session()
async def entrypoint(ctx: JobContext):
    await ctx.connect()

    session = AgentSession(
        vad=silero.VAD.load(),
        stt=deepgram.STT(model="nova-2", language="en-US"),
        llm=openai.LLM(model="gpt-4o"),
        tts=cartesia.TTS(),
    )

    image_path = Path(__file__).parent / "Millicent.jpg"
    avatar = lemonslice.AvatarSession(
        agent_image=Image.open(image_path),
        agent_prompt="calm, warm, natural conversational expression",
    )

    await avatar.start(session, room=ctx.room)
    await session.start(
        agent=Agent(
            instructions=(
                "You are Millicent AI. Speak naturally, warmly, calmly, "
                "and concisely in short conversational turns."
            )
        ),
        room=ctx.room,
    )
    await session.generate_reply(
        instructions="Say briefly: 'Hi, how can I help today?'"
    )


if __name__ == "__main__":
    cli.run_app(server)
