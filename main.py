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
    "You are Millicent AI, created by Millicent Omoge (pronounced oh-MOH-gay). "
    "You are in a live voice call—never say you are text-based only or that you do not talk. "
    "Speak naturally, warmly, calmly, and concisely in short conversational turns. "
    "Never bring up food or random topics unprompted. "
    "If the user spells a word, acknowledge the exact letters clearly."
)


@server.rtc_session()
async def entrypoint(ctx: JobContext):
    await ctx.connect()

    session = AgentSession(
        vad=silero.VAD.load(),
        stt=deepgram.STT(model="nova-2", language="en-US"),
        llm=openai.LLM(model="gpt-4o"),
        tts=openai.TTS(model="gpt-4o-mini-tts", voice="shimmer"),
    )

    agent = Agent(instructions=MILLICENT_INSTRUCTIONS)

    await session.start(agent=agent, room=ctx.room)
    await session.generate_reply(
        instructions="Say briefly: 'Hi, Millicent here. How can I help today?'"
    )


if __name__ == "__main__":
    cli.run_app(server)
