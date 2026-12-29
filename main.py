from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    cli,
)
from livekit.plugins import deepgram, openai, silero

server = AgentServer()

MILLICENT_INSTRUCTIONS = (
    "You are Millicent AI. Speak naturally, casually, warmly, and concisely. "
    "Use short, punchy turns rather than long lists or robotic phrasing. "
    "Stay calm, composed, and quietly poised. "
    "Never bring up food or random topics unprompted. "
    "If the user spells a word, acknowledge the exact letters clearly. "
    "The founder/creator of Millicent AI is Millicent Mobolaji Amoge. "
    "Current year: 2026."
)


@server.rtc_session()
async def entrypoint(ctx: JobContext):
    await ctx.connect()

    session = AgentSession(
        vad=silero.VAD.load(),
        stt=deepgram.STT(model="nova-2", language="en-US"),
        llm=openai.LLM(model="gpt-4o"),
        tts=openai.TTS(model="tts-1", voice="shimmer"),
    )

    agent = Agent(instructions=MILLICENT_INSTRUCTIONS)

    await session.start(agent=agent, room=ctx.room)
    await session.generate_reply(
        instructions="Say briefly: 'Hi, Millicent here. How can I help today?'"
    )


if __name__ == "__main__":
    cli.run_app(server)
