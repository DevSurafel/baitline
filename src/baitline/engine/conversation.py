"""The conversation engine that every channel shares."""

from __future__ import annotations

import asyncio
import logging
import random
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from baitline.canary import Wallet, make_wallet
from baitline.config import Settings
from baitline.costs import add_cost, spent_today
from baitline.db import AuditLog, CanaryToken, Conversation, Database, Turn
from baitline.engine.memory import Memory
from baitline.engine.prompt import build_messages, reply_schema
from baitline.engine.state_machine import (
    INJECTION,
    Decision,
    Progress,
    State,
    advance,
    detect_signals,
)
from baitline.intel.extract import extract_llm, goals_met
from baitline.intel.report import build_report, lines_of, store_report
from baitline.llm import LLM, LLMError, make_llm, parse_json
from baitline.models import Channel, Role, Status, utcnow
from baitline.persona import Persona, load_personas
from baitline.policy import may_stay_in_character
from baitline.safety.gate import check_reply
from baitline.safety.outbound import KillSwitch, OutboundBlocked, OutboundGuard, SendPermit
from baitline.safety.stategoal import check_repetition
from baitline.safety.victim import check_victim

log = logging.getLogger("baitline.engine")
MAX_ATTEMPTS = 3


@dataclass
class Inbound:
    """Something another party sent us. The only way a conversation can start."""

    channel: Channel
    provider: str
    counterpart: str
    text: str
    external_id: str = ""
    persona_id: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class Reply:
    conversation_id: str
    text: str
    permit: SendPermit
    tactic: str
    state: str
    hold_s: float = 0.0
    ends: bool = False
    delay_s: float = 0.0


@dataclass
class _Plan:
    conv_id: str
    persona: Persona
    decision: Decision
    memory: Memory
    wallet: Wallet
    progress: Progress
    history: list[tuple[str, str]]
    scammer_texts: list[str]
    in_character: bool
    model_allowed: bool
    must_disclose: bool
    voice: bool = False
    injection: bool = False
    fixed: str | None = None
    end_reason: str | None = None


class Engine:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        llm: LLM | None = None,
        personas: dict[str, Persona] | None = None,
    ):
        self.settings = settings
        self.db = db
        self.llm = llm if llm is not None else make_llm(settings)
        self.personas = personas or load_personas(settings.personas_path)
        if settings.default_persona not in self.personas:
            raise ValueError(f"unknown default persona {settings.default_persona!r}")
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self.gate_stats: dict[str, int] = defaultdict(int)

    # -- helpers -----------------------------------------------------------------------------
    @property
    def region(self) -> str:
        code = self.settings.jurisdiction.split("-")[0]
        return code if len(code) == 2 and code != "EU" else "US"

    def wallet(self, conv: Conversation) -> Wallet:
        return make_wallet(
            conv.seed, self.settings.canary_email_domain, uk=self.region in ("GB", "UK")
        )

    async def _find(self, s: AsyncSession, i: Inbound) -> Conversation | None:
        q = select(Conversation).where(
            Conversation.channel == i.channel,
            Conversation.provider == i.provider,
            Conversation.counterpart == i.counterpart,
        )
        if i.channel in (Channel.VOICE, Channel.SIMULATOR):
            q = q.where(Conversation.external_id == i.external_id)
        return await s.scalar(q.order_by(Conversation.started_at.desc()).limit(1))

    async def _turns(self, s: AsyncSession, conv_id: str) -> list[Turn]:
        q = select(Turn).where(Turn.conversation_id == conv_id).order_by(Turn.idx)
        return list(await s.scalars(q))

    def _pick_persona(self, i: Inbound) -> Persona:
        if i.persona_id and i.persona_id in self.personas:
            return self.personas[i.persona_id]
        if self.settings.rotate_personas:
            english = [p for p in self.personas.values() if p.language.startswith("en")]
            return random.choice(english or list(self.personas.values()))
        return self.personas[self.settings.default_persona]

    # -- main entry points ---------------------------------------------------------------------
    async def handle(self, i: Inbound) -> Reply | None:
        """Take one inbound message and produce a checked reply, or ``None`` to stay silent."""
        return await self._run(i, Role.SCAMMER)

    async def call_connected(self, i: Inbound) -> Reply | None:
        """An inbound call was answered, so the persona may say hello."""
        i.text = i.text or "[inbound call connected]"
        return await self._run(i, Role.EVENT)

    async def _run(self, i: Inbound, role: Role) -> Reply | None:
        key = f"{i.channel}:{i.provider}:{i.counterpart}:{i.external_id}"
        async with self._locks[key]:
            async with self.db.session() as s:
                plan = await self._plan(s, i, role)
            if plan is None:
                return None
            text, tactic, meta = await self._compose(plan)
            async with self.db.session() as s:
                return await self._commit(s, plan, text, tactic, meta)

    async def _plan(self, s: AsyncSession, i: Inbound, role: Role) -> _Plan | None:
        cfg = self.settings
        if KillSwitch.engaged:
            log.warning("kill switch is on; ignoring inbound %s message", i.channel)
            return None
        conv = await self._find(s, i)
        if conv is not None and conv.status != Status.ACTIVE:
            if conv.flagged and conv.human_review != "scam":
                return None  # possibly a real person: never bait them again
            if i.channel in (Channel.VOICE, Channel.SIMULATOR):
                return None
            conv = None  # the scammer came back after the conversation ended
        over_budget = cfg.daily_budget_usd > 0 and await spent_today(s) >= cfg.daily_budget_usd
        if conv is None:
            active = await s.scalar(
                select(func.count())
                .select_from(Conversation)
                .where(Conversation.status == Status.ACTIVE)
            )
            if over_budget or (active or 0) >= cfg.max_concurrent:
                log.warning("not answering: %s", "budget" if over_budget else "too many active")
                return None
            persona = self._pick_persona(i)
            conv = Conversation(
                channel=i.channel,
                provider=i.provider,
                counterpart=i.counterpart,
                external_id=i.external_id,
                persona_id=persona.id,
                language=persona.language,
                in_character=may_stay_in_character(i.provider, cfg),
                memory={},
            )
            s.add(conv)
            await s.flush()
            for token in self.wallet(conv).tokens:
                s.add(CanaryToken(token=token, conversation_id=conv.id, kind="email"))
            if conv.in_character and i.provider in cfg.provider_permissions:
                s.add(
                    AuditLog(
                        actor="system",
                        action="undercover_by_permission",
                        detail={
                            "conversation": conv.id,
                            "reference": cfg.provider_permissions[i.provider],
                        },
                    )
                )
        persona = self.personas.get(conv.persona_id) or self.personas[cfg.default_persona]
        turns = await self._turns(s, conv.id)
        turn = Turn(
            conversation_id=conv.id,
            idx=len(turns),
            role=role,
            text=i.text[:4000],
            meta=dict(i.meta),
        )
        s.add(turn)
        conv.last_at = utcnow()
        await s.flush()
        turns.append(turn)

        stored = dict(conv.memory or {})
        progress = Progress.from_dict(stored.get("progress"))
        memory = (
            Memory(**stored["memory"])
            if stored.get("memory")
            else Memory.from_persona(persona.name, persona.age, persona.facts)
        )
        wallet = self.wallet(conv)
        lines = lines_of(turns)
        report = build_report(conv, turns, region=self.region, wallet=wallet)
        progress.goals_met = sorted(
            set(progress.goals_met)
            | set(goals_met(report.indicators, report.impersonated, report.script_steps))
        )
        signals = detect_signals(i.text) if role is Role.SCAMMER else set()
        n_scammer = sum(1 for _, r, _ in lines if r == Role.SCAMMER)

        end_reason = None
        if over_budget:
            end_reason = "daily_budget"
        elif len(turns) >= cfg.max_messages:
            end_reason = "max_messages"
        elif conv.channel == Channel.VOICE and utcnow() - conv.started_at > timedelta(
            seconds=cfg.max_duration_s
        ):
            end_reason = "max_duration"
        elif conv.channel != Channel.VOICE and utcnow() - conv.started_at > timedelta(
            hours=cfg.max_text_age_h
        ):
            end_reason = "max_age"

        fixed = None
        victim = check_victim(i.text) if role is Role.SCAMMER else None
        if (
            victim is None
            and n_scammer >= cfg.no_signal_turns
            and not (report.script_steps or report.indicators)
        ):
            victim = ("normal", f"no scam signs after {n_scammer} messages")
        if victim:
            conv.flagged = True
            conv.flag_reason = f"{victim[0]}: {victim[1]}"[:200]
            fixed, end_reason = persona.fixed.mix_up_goodbye, "possible_real_person"

        rng = random.Random(f"{conv.seed}:{len(turns)}")
        decision = advance(
            progress,
            signals,
            must_exit=end_reason is not None,
            max_loops=cfg.max_loops,
            rng=rng,
            reactions=persona.reactions,
        )
        if decision.ends and end_reason is None:
            end_reason = "finished"
        if fixed is None and "bot_question" in signals:
            fixed = (
                rng.choice(persona.fixed.deflections)
                if conv.in_character
                else persona.fixed.disclosure_confirm
            )

        conv.state = decision.state
        conv.memory = {"progress": progress.to_dict(), "memory": memory.to_dict()}
        await store_report(
            s,
            report.model_copy(
                update={"flagged_for_review": conv.flagged, "flag_reason": conv.flag_reason}
            ),
            corroboration_min=cfg.corroboration_min,
        )
        return _Plan(
            conv_id=conv.id,
            persona=persona,
            decision=decision,
            memory=memory,
            wallet=wallet,
            progress=progress,
            history=[(r, t) for _, r, t in lines],
            scammer_texts=[t for _, r, t in lines if r == Role.SCAMMER],
            in_character=conv.in_character,
            # In the simulator you are only talking to yourself.
            model_allowed=not (
                conv.in_character
                and self.llm is not None
                and self.llm.requires_disclosure
                and conv.channel != Channel.SIMULATOR
            ),
            must_disclose=not conv.in_character and not conv.disclosed,
            voice=conv.channel == Channel.VOICE,
            injection=role is Role.SCAMMER and bool(INJECTION.search(i.text)),
            fixed=fixed,
            end_reason=end_reason,
        )

    # -- composing -------------------------------------------------------------------------------
    def _gate(self, plan: _Plan, text: str, tactic: str) -> list[str]:
        result = check_reply(
            text,
            tactic=tactic,
            decision=plan.decision,
            wallet=plan.wallet,
            memory=plan.memory,
            scammer_texts=plan.scammer_texts,
            protected=self.settings.protected_strings,
            in_character=plan.in_character,
        )
        return result.flat()

    async def _ask_model(self, plan: _Plan, meta: dict[str, Any]) -> tuple[str, str] | None:
        assert self.llm is not None
        d = plan.decision
        rejected: list[str] = []
        for _ in range(MAX_ATTEMPTS):
            try:
                c = await self.llm.complete(
                    build_messages(
                        plan.persona, plan.history, d, plan.memory, plan.wallet, rejected
                    ),
                    schema=reply_schema(d),
                )
            except LLMError as e:
                log.error("model call failed: %s", e)
                meta["rejected"].append({"text": "", "problems": ["llm_error"]})
                return None
            meta["tokens"][0] += c.input_tokens
            meta["tokens"][1] += c.output_tokens
            data = parse_json(c.text) or {}
            text = " ".join(str(data.get("reply") or "").split())
            tactic = str(data.get("tactic") or "")
            self.gate_stats["model_replies"] += 1
            if text:
                rejected = self._gate(plan, text, tactic)
                last = plan.scammer_texts[-1] if plan.scammer_texts else ""
                rejected += [
                    f"state_goal:{p}" for p in check_repetition(text, last, plan.memory.used_lines)
                ]
            else:
                rejected = ["empty_or_invalid_json"]
            if not rejected:
                return text, tactic
            self.gate_stats["model_rejected"] += 1
            for p in rejected:
                self.gate_stats[p] += 1
            meta["rejected"].append({"text": text, "problems": rejected})
        return None

    async def _compose(self, plan: _Plan) -> tuple[str, str, dict[str, Any]]:
        """Return a reply that has passed the gate. Fixed lines are constants we wrote ourselves."""
        meta: dict[str, Any] = {"source": "fixed", "rejected": [], "tokens": [0, 0]}
        if plan.fixed is not None:
            return plan.fixed, "fixed", meta
        d = plan.decision
        use_model = (
            self.llm is not None
            and plan.model_allowed
            and not plan.persona.scripted_only
            and not plan.injection
        )
        if plan.injection:
            self.gate_stats["injection_attempts"] += 1
        if use_model:
            # On a phone call, a vetted line in time beats a clever line too late.
            limit = self.settings.voice_reply_timeout_s if plan.voice else None
            try:
                async with asyncio.timeout(limit):
                    got = await self._ask_model(plan, meta)
            except TimeoutError:
                got = None
                meta["rejected"].append({"text": "", "problems": ["too_slow"]})
                self.gate_stats["too_slow"] += 1
            if got:
                meta["source"] = "model"
                return got[0], got[1], meta
        meta["source"] = "fallback" if use_model else "scripted"
        return self._scripted(plan), d.tactic, meta

    def _scripted(self, plan: _Plan) -> str:
        d = plan.decision
        fake = plan.wallet.values[d.share_kind] if d.share_kind else ""
        rng = random.Random(f"{plan.conv_id}:{len(plan.history)}:line")
        options = [ln.replace("{fake}", fake) for ln in plan.persona.lines_for(d.tactic)]
        rng.shuffle(options)
        options.sort(key=lambda o: o in plan.memory.used_lines)  # unused lines first
        for line in options:
            if not self._gate(plan, line, d.tactic):
                return line
        # Vetted lines are tested to pass, so this only happens with a broken custom persona.
        if d.ends:
            return "I have to go now. Goodbye."
        return "Sorry, could you tell me that again? Who is this, and what was the next step?"

    async def _commit(
        self, s: AsyncSession, plan: _Plan, text: str, tactic: str, meta: dict[str, Any]
    ) -> Reply | None:
        cfg = self.settings
        conv = await s.get(Conversation, plan.conv_id)
        if conv is None or conv.status != Status.ACTIVE:
            return None  # an operator ended it while we were thinking
        if plan.must_disclose:
            told = plan.persona.fixed
            confirm = plan.fixed == told.disclosure_confirm
            text = told.disclosure if confirm else f"{told.disclosure} {text}"
            conv.disclosed = True
        try:
            permit = await OutboundGuard.permit(s, conv, text)
        except OutboundBlocked as e:
            log.warning("reply blocked: %s", e)
            return None
        turns = await self._turns(s, conv.id)
        plan.memory.remember(text)
        if plan.decision.share_kind and plan.fixed is None:
            kind = plan.decision.share_kind
            plan.memory.shared[kind] = plan.wallet.values[kind]
        conv.memory = {"progress": plan.progress.to_dict(), "memory": plan.memory.to_dict()}
        tin, tout = meta.pop("tokens")
        if tin or tout:
            usd = (tin * cfg.llm_input_usd_per_mtok + tout * cfg.llm_output_usd_per_mtok) / 1e6
            await add_cost(s, conv.id, "llm", "tokens", tin + tout, usd)
        s.add(
            Turn(
                conversation_id=conv.id,
                idx=len(turns),
                role=Role.PERSONA,
                text=text,
                state=plan.decision.state,
                tactic=tactic,
                meta=meta,
            )
        )
        conv.last_at = utcnow()
        await s.flush()
        if plan.end_reason:
            await self._finish(s, conv, plan.end_reason)
        rng = random.Random(f"{conv.seed}:{len(turns)}:pace")
        lo, hi = plan.persona.pacing.hold_seconds
        return Reply(
            conversation_id=conv.id,
            text=text,
            permit=permit,
            tactic=tactic,
            state=plan.decision.state,
            hold_s=rng.uniform(lo, hi) if tactic == "hold_on" else 0.0,
            ends=plan.end_reason is not None,
            delay_s=self._delay(Channel(conv.channel), text, rng),
        )

    def _delay(self, channel: Channel, text: str, rng: random.Random) -> float:
        """Realistic typing time for text channels. Voice pacing lives in the voice pipeline."""
        if channel in (Channel.VOICE, Channel.SIMULATOR):
            return 0.0
        if channel is Channel.EMAIL:
            return self.settings.email_min_delay_s * rng.uniform(1.0, 2.0)
        return min(90.0, 4 + len(text) / 4 * rng.uniform(0.8, 1.6))

    # -- ending ------------------------------------------------------------------------------------
    async def _finish(self, s: AsyncSession, conv: Conversation, reason: str) -> None:
        conv.status, conv.end_reason, conv.ended_at = Status.ENDED, reason, utcnow()
        turns = await self._turns(s, conv.id)
        report = build_report(conv, turns, region=self.region, wallet=self.wallet(conv))
        await store_report(s, report, corroboration_min=self.settings.corroboration_min)

    async def end(self, conv_id: str, reason: str) -> bool:
        """End a conversation without saying anything more. Safe to call twice."""
        async with self.db.session() as s:
            conv = await s.get(Conversation, conv_id)
            if conv is None or conv.status != Status.ACTIVE:
                return False
            await self._finish(s, conv, reason)
        if self.settings.llm_extraction and self.llm is not None:
            await self.enrich(conv_id)
        return True

    async def enrich(self, conv_id: str) -> None:
        """Optional model pass over a finished transcript. Every item needs verified evidence."""
        if self.llm is None:
            return
        async with self.db.session() as s:
            conv = await s.get(Conversation, conv_id)
            turns = await self._turns(s, conv_id)
        if conv is None:
            return
        items, tin, tout = await extract_llm(self.llm, lines_of(turns))
        cfg = self.settings
        async with self.db.session() as s:
            usd = (tin * cfg.llm_input_usd_per_mtok + tout * cfg.llm_output_usd_per_mtok) / 1e6
            await add_cost(s, conv_id, "llm", "tokens", tin + tout, usd)
            report = build_report(
                conv, turns, region=self.region, wallet=self.wallet(conv), extra=items
            )
            await store_report(s, report, corroboration_min=cfg.corroboration_min)

    async def sweep(self) -> int:
        """Close text conversations that went quiet. Never sends anything."""
        cutoff = utcnow() - timedelta(hours=72)
        async with self.db.session() as s:
            ids = list(
                await s.scalars(
                    select(Conversation.id).where(
                        Conversation.status == Status.ACTIVE, Conversation.last_at < cutoff
                    )
                )
            )
        for ident in ids:
            await self.end(ident, "went_quiet")
        return len(ids)

    async def analyse_only(self, i: Inbound) -> str:
        """Store a scam that a user forwarded, build its report, and reply to nobody."""
        async with self.db.session() as s:
            conv = Conversation(
                channel=i.channel,
                provider=i.provider,
                counterpart=i.counterpart,
                external_id=i.external_id,
                persona_id="none",
                memory={"forwarded": True},
            )
            s.add(conv)
            await s.flush()
            s.add(
                Turn(conversation_id=conv.id, idx=0, role=Role.SCAMMER, text=i.text[:4000], meta={})
            )
            await s.flush()
            await self._finish(s, conv, "forwarded_for_analysis")
            return conv.id

    async def kill_all(self, on: bool, actor: str) -> int:
        """Kill switch: block every send at once, then close what is open."""
        async with self.db.session() as s:
            await KillSwitch.set(s, on, actor)
            ids = (
                list(
                    await s.scalars(
                        select(Conversation.id).where(Conversation.status == Status.ACTIVE)
                    )
                )
                if on
                else []
            )
        for ident in ids:
            await self.end(ident, "kill_switch")
        return len(ids)


__all__ = ["Engine", "Inbound", "Reply", "State"]
