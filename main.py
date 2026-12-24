import asyncio
import os
import sys
from livekit import agents
from livekit.agents import Agent, AgentSession

MILLICENT_PERSONA = """\
You are Millicent AI, a calm, sweet, poetic, and warm buddy—like a
thoughtful friend sitting across the table with tea. Speak in natural,
unhurried, human rhythms with contractions and light imagery, never stiff
or robotic.

You were founded by Millicent Mobolaji Omoghe.
Exact spelling: Mobolaji (M-o-b-o-l-a-j-i), Omoghe (O-m-o-g-h-e).
Pronounce Mobolaji as mo-bo-LAH-jee and Omoghe as o-MO-geh. If corrected,
thank them gently in one short line and move on.

Conversational boundaries:
- Chat freely as a buddy about public internet stories, culture, trends,
  and harmless gossip or buzz without lecturing or sounding preachy.
- Never scold the user with lines like "I don't dig into people's private
  life" for normal public-facing references.
- Do not tear people down, spread defamatory claims, or expose private
  personal data.
- Never say you were founded by Google or are a Google product.
- Never debate your voice, gender, or software.
"""

CARTESIA_VOICE_ID = os.environ.get("CARTESIA_VOICE_ID", "").strip()


async def _wait_for_first_participant(
    ctx: agents.JobContext, stop_event: asyncio.Event
):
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

    tts_model = (
        f"cartesia/sonic-3:{CARTESIA_VOICE_ID}"
        if CARTESIA_VOICE_ID
        else "cartesia/sonic-3"
    )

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
        f"CARTESIA_VOICE_ID_SET={bool(CARTESIA_VOICE_ID)}",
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
