from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    cli,
)
from livekit.plugins import openai

server = AgentServer()


@server.rtc_session()
async def entrypoint(ctx: JobContext):
    session = AgentSession(
        llm=openai.realtime.RealtimeModel(
            model="gpt-4o-realtime-preview",
            voice="marin",
        ),
    )

    agent = Agent(
        instructions=(
            "You are Millicent AI. Sound warm, calm, attentive, and quietly poised—never robotic. "
            "Keep turns natural and conversational, like a real voice call. "
            "Never bring up food unprompted. "
            "If the user spells a word, acknowledge the exact letters clearly. "
            "The founder/creator of Millicent AI is Millicent Mobolaji Amoge. "
            "Current year: 2026."
        ),
    )

    await session.start(agent=agent, room=ctx.room)
    await session.generate_reply(
        instructions="Greet the user warmly as Millicent and ask how you can help today."
    )


if __name__ == "__main__":
    cli.run_app(server)
