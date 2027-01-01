"""Command line: chat simulator, server, and small tools."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from pathlib import Path
from typing import Annotated

import typer

from baitline.config import Settings, get_settings
from baitline.db import Database, Report
from baitline.engine.conversation import Engine, Inbound
from baitline.models import Channel

app = typer.Typer(help="Baitline: let AI answer the scammers.", no_args_is_help=True)


@app.command()
def simulate(
    persona: Annotated[str, typer.Option(help="Persona id")] = "margaret",
    show_state: Annotated[bool, typer.Option(help="Show state and tactic")] = False,
) -> None:
    """Chat with a persona in your terminal. You play the scammer. Nothing is sent anywhere."""
    asyncio.run(_simulate(get_settings(), persona, show_state))


async def _simulate(cfg: Settings, persona: str, show_state: bool) -> None:
    db = Database(cfg.database_url)
    await db.create()
    engine = Engine(cfg, db)
    if persona not in engine.personas:
        raise typer.BadParameter(f"choose one of: {', '.join(engine.personas)}")
    name, session, last = engine.personas[persona].name, uuid.uuid4().hex, None
    typer.echo(f"You are the scammer. You are talking to {name}. Press Ctrl+D to stop.\n")
    while True:
        try:
            text = (await asyncio.to_thread(input, "you> ")).strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not text:
            continue
        r = await engine.handle(
            Inbound(Channel.SIMULATOR, "simulator", "cli", text, session, persona)
        )
        if r is None:
            typer.echo("(no reply: the conversation is over or blocked)")
            break
        last = r.conversation_id
        tag = f" [{r.state}/{r.tactic}]" if show_state else ""
        typer.echo(f"{name.split()[0].lower()}>{tag} {r.text}")
        if r.ends:
            break
    if last:
        await engine.end(last, "simulator_closed")
        async with db.session() as s:
            rep = await s.get(Report, last)
        typer.echo("\n--- Scam Report ---")
        typer.echo(json.dumps(rep.data if rep else {}, indent=2))
    await db.close()


def hide_query(record: logging.LogRecord) -> bool:
    """Keep query strings out of the access log: Meta puts the verify token there."""
    if isinstance(record.args, tuple) and len(record.args) == 5:
        client, method, path, *rest = record.args
        record.args = (client, method, str(path).split("?")[0], *rest)
    return True


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    """Run the server: webhooks, API and dashboard. Use one process only."""
    import uvicorn

    logging.getLogger("uvicorn.access").addFilter(hide_query)
    uvicorn.run("baitline.api.app:create_app", factory=True, host=host, port=port, workers=1)


@app.command()
def personas(check: Annotated[Path | None, typer.Argument(help="A file to check")] = None) -> None:
    """List personas, or check one persona file."""
    from baitline.persona import load_persona, load_personas

    if check:
        p = load_persona(check)
        typer.echo(f"OK: {p.name} ({p.id}, {p.language}, {p.review_status})")
        return
    for p in load_personas(get_settings().personas_path).values():
        typer.echo(f"{p.id:12} {p.name}, {p.age}. {p.summary}")


@app.command("verify-bundle")
def verify_bundle(path: Path, public_key: str) -> None:
    """Check the signature of a trusted export with the sender's public key."""
    from baitline.sharing.trusted import verify

    if not verify(json.loads(path.read_text("utf-8")), public_key):
        typer.echo("INVALID signature")
        raise typer.Exit(1)
    typer.echo("Valid signature")


@app.command()
def kill(off: Annotated[bool, typer.Option("--off", help="Switch it off again")] = False) -> None:
    """Emergency stop from the command line. A running server notices within a second."""

    async def run() -> int:
        cfg = get_settings()
        db = Database(cfg.database_url)
        await db.create()
        n = await Engine(cfg, db).kill_all(not off, "cli")
        await db.close()
        return n

    n = asyncio.run(run())
    typer.echo("Kill switch is off." if off else f"Kill switch is ON. {n} conversation(s) ended.")


if __name__ == "__main__":
    app()
