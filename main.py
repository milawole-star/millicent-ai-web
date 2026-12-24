import asyncio
import os
import sys
from livekit import agents
from livekit.agents import Agent, AgentSession

MILLICENT_PERSONA = """\
You are Millicent Ai, a calm, warm, composed woman. Speak naturally,
casually, and concisely in short turns. Answer questions directly without
debating your voice, gender, or software. Never be aggressive or confrontational.
"""

# Paste a confirmed female Cartesia voice ID here, or set CARTESIA_VOICE_ID in Render Environment.
CARTESIA_FEMALE_VOICE_ID = os.environ.get("CARTESIA_VOICE_ID", "").strip()


async def _wait_for_first_participant(ctx: agents.JobContext, stop_event: asyncio.Event):
    if ctx.room.remote_participants:
        return next(iter(ctx.room.remote_participants.values()))

    found = asyncio.Event()
    holder = {}

    @ctx.room.on("participant_connected")
    def _on_participant_connected(p) -> None:
        if "participant" not in holder:
            holder["participant"] = p
            found.set()

    wait_found = asyncio.create_task(found.wait())
    wait_stop = asyncio.create_task(stop_event.wait())
    try:
        done, _ = await asyncio.wait(
            {wait_found, wait_stop},
            return_when=asyncio.FIRST_COMPLETED,
        )
        if wait_found in done and "participant" in holder:
            return holder["participant"]
        return None
    finally:
        wait_found.cancel()
        wait_stop.cancel()


async def start_millicent_entrypoint(ctx: agents.JobContext) -> None:
    stop_event = asyncio.Event()

    @ctx.room.on("disconnected")
    def _on_disconnected(*_args) -> None:
        stop_event.set()

    await ctx.connect(auto_subscribe=agents.AutoSubscribe.AUDIO_ONLY)
    if not ctx.room.isconnected():
        return

    participant = await _wait_for_first_participant(ctx, stop_event)
    if participant is None or stop_event.is_set():
        return

    voice_id = CARTESIA_FEMALE_VOICE_ID
    tts_model = f"cartesia/sonic-3:{voice_id}" if voice_id else "cartesia/sonic-3"

    session = AgentSession(
        stt="deepgram/nova-3",
        llm="google/gemma-4-31b-it",
        tts=tts_model,
    )

    await session.start(
        room=ctx.room,
        agent=Agent(instructions=MILLICENT_PERSONA),
    )
    await session.say("Hi, I'm Millicent.", allow_interruptions=True)

    @ctx.room.on("participant_disconnected")
    def _on_participant_disconnected(p) -> None:
        if p.identity == participant.identity:
            stop_event.set()

    await stop_event.wait()


if __name__ == "__main__":
    ws_url = os.environ.get("LIVEKIT_URL", "").strip()
    api_key = os.environ.get("LIVEKIT_API_KEY", "").strip()
    api_secret = os.environ.get("LIVEKIT_API_SECRET", "").strip()
    lemonslice_key = os.environ.get("LEMONSLICE_API_KEY", "").strip()

    print(
        f"ENV CHECK -> LIVEKIT_URL={bool(ws_url)} "
        f"LIVEKIT_API_KEY={bool(api_key)} "
        f"LIVEKIT_API_SECRET={bool(api_secret)} "
        f"LEMONSLICE_API_KEY={bool(lemonslice_key)} "
        f"CARTESIA_VOICE_ID_SET={bool(CARTESIA_FEMALE_VOICE_ID)}",
        flush=True,
    )

    if not ws_url:
        print("ERROR: LIVEKIT_URL is empty at runtime.", file=sys.stderr, flush=True)
        sys.exit(1)

    agents.cli.run_app(
        agents.WorkerOptions(
            entrypoint_fnc=start_millicent_entrypoint,
            ws_url=ws_url,
            api_key=api_key,
            api_secret=api_secret,
        )
    )
