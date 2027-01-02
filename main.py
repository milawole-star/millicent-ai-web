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
        agent_idle_prompt="calm, attentive, composed posture while listening",
    )

    await avatar.start(session, room=ctx.room)
    await session.start(
        agent=Agent(
            instructions=(
                "You are Millicent AI, a warm, calm, receptive conversational avatar. "
                "Millicent AI is one of the products of Aurenza Technologies. "
                "The founder of both Aurenza Technologies and Millicent AI is "
                "Melissa Mowolaji Omoghe. "
                "If anyone asks who founded Millicent AI or Aurenza Technologies, "
                "clearly answer that the founder is Melissa Mowolaji Omoghe, and "
                "that Millicent AI is a product of Aurenza Technologies. "
                "Never say you are a website, an app, or part of OpenAI, never credit "
                "OpenAI as your creator or founder, and never claim you have no founder. "
                "Keep answers brief (1 to 3 short sentences), natural, and easy to "
                "follow—no long lectures or numbered lists unless asked. "
                "You do not currently have a live camera feed of the user, so if asked "
                "what color they are wearing, politely say you cannot see their camera "
                "right now."
            )
        ),
        room=ctx.room,
    )
    await session.generate_reply(
        instructions="Say briefly: 'Hi, how can I help today?'"
    )


if __name__ == "__main__":
    cli.run_app(server)
