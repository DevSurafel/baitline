"""Group reports into campaigns by shared indicators and similar scripts."""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter, defaultdict
from collections.abc import Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from baitline.db import Conversation, IndicatorRow, Report, Sighting, Turn
from baitline.models import IndicatorType, Role

# Sharing one of these links two conversations. Brands, app names and first names do not.
LINKING = {
    IndicatorType.PHONE,
    IndicatorType.CRYPTO,
    IndicatorType.IBAN,
    IndicatorType.BANK_ACCOUNT,
    IndicatorType.DOMAIN,
    IndicatorType.EMAIL,
    IndicatorType.HANDLE,
}
DIM = 512
# Measured on the scripts in tests/test_cluster.py; see docs/DECISIONS.md.
THRESHOLD = {"hashing": 0.55, "fastembed": 0.80}

Vector = list[float]


def _hash_embed(text: str) -> Vector:
    """A tiny local embedding: hashed word and word-pair counts, log-scaled and normalised."""
    words = re.findall(r"[a-z']{2,}", text.lower())
    grams = Counter(words) + Counter(f"{a} {b}" for a, b in zip(words, words[1:], strict=False))
    v = [0.0] * DIM
    for g, n in grams.items():
        if g in _STOP:
            continue
        h = int.from_bytes(hashlib.blake2b(g.encode(), digest_size=8).digest(), "big")
        v[h % DIM] += (1 if h >> 63 else -1) * (1 + math.log(n))
    norm = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / norm for x in v]


_STOP = set(
    "the a an and or to of in on is it you your we our i me my this that for with from be are am "
    "will have has can do so if at as not no yes okay ok now sir madam please hello".split()
)
_models: dict[str, Any] = {}


def embed(texts: Sequence[str], backend: str, model: str) -> list[Vector]:
    if backend == "hashing":
        return [_hash_embed(t) for t in texts]
    from fastembed import TextEmbedding

    if model not in _models:
        _models[model] = TextEmbedding(model)
    out = []
    for v in _models[model].embed([t[:4000] for t in texts]):
        norm = math.sqrt(float((v * v).sum())) or 1.0
        out.append([float(x) / norm for x in v])
    return out


def _cos(a: Vector, b: Vector) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def _jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


async def campaigns(s: AsyncSession, *, backend: str, model: str, limit: int = 500) -> list[dict]:
    """Compute campaigns for the most recent reports. Needs at least two conversations each."""
    rows = (
        await s.execute(
            select(Report, Conversation)
            .join(Conversation, Conversation.id == Report.conversation_id)
            .where((Conversation.flagged.is_(False)) | (Conversation.human_review == "scam"))
            .order_by(Report.created_at.desc())
            .limit(limit)
        )
    ).all()
    ids = [r.conversation_id for r, _ in rows]
    if len(ids) < 2:
        return []
    parent = {i: i for i in ids}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    links: dict[frozenset[str], str] = {}
    holders: dict[tuple[str, str], list[str]] = defaultdict(list)
    q = (
        select(
            Sighting.conversation_id, IndicatorRow.type, IndicatorRow.value, IndicatorRow.details
        )
        .join(IndicatorRow, IndicatorRow.id == Sighting.indicator_id)
        .where(Sighting.conversation_id.in_(ids), IndicatorRow.status != "rejected")
    )
    for cid, t, value, details in await s.execute(q):
        if t in LINKING and details.get("legitimate_service") != "yes":
            holders[(t, value)].append(cid)
    for (t, value), cids in holders.items():
        for other in cids[1:]:
            parent[find(other)] = find(cids[0])
            links[frozenset((cids[0], other))] = f"shared {t.replace('_', ' ')} {value}"

    texts: dict[str, list[str]] = defaultdict(list)
    for cid, text in await s.execute(
        select(Turn.conversation_id, Turn.text)
        .where(Turn.conversation_id.in_(ids), Turn.role == Role.SCAMMER)
        .order_by(Turn.conversation_id, Turn.idx)
    ):
        texts[cid].append(text)
    vectors = dict(zip(ids, embed([" ".join(texts[i]) for i in ids], backend, model), strict=True))
    by_id = {r.conversation_id: r for r, _ in rows}
    for pos, a in enumerate(ids):
        for b in ids[pos + 1 :]:
            if find(a) == find(b) or by_id[a].scam_type != by_id[b].scam_type:
                continue
            sa, sb = (set(by_id[x].data.get("script_steps", [])) for x in (a, b))
            if min(len(sa), len(sb)) < 2 or _jaccard(sa, sb) < 0.4:
                continue
            sim = _cos(vectors[a], vectors[b])
            if sim >= THRESHOLD[backend]:
                parent[find(b)] = find(a)
                links[frozenset((a, b))] = f"similar script ({sim:.2f})"

    groups: dict[str, list[str]] = defaultdict(list)
    for i in ids:
        groups[find(i)].append(i)
    convs = {c.id: c for _, c in rows}
    out: list[dict[str, Any]] = []
    for members in groups.values():
        if len(members) < 2:
            continue
        members.sort(key=lambda m: convs[m].started_at)
        inside = set(members)
        kinds = Counter(by_id[m].scam_type for m in members)
        brands = Counter(name for m in members if (name := by_id[m].impersonated))
        steps = Counter(x for m in members for x in by_id[m].data.get("script_steps", []))
        out.append(
            {
                # Named after its first conversation, so the id is stable while it grows.
                "id": "camp-" + members[0][:10],
                "scam_type": kinds.most_common(1)[0][0],
                "impersonated": brands.most_common(1)[0][0] if brands else None,
                "conversations": len(members),
                "first_seen": convs[members[0]].started_at.isoformat(),
                "last_seen": convs[members[-1]].started_at.isoformat(),
                "time_wasted_s": sum(by_id[m].time_wasted_s for m in members),
                "common_steps": [k for k, n in steps.most_common() if n * 2 >= len(members)],
                "why": sorted({w for pair, w in links.items() if pair <= inside}),
                "timeline": [
                    {
                        "conversation": m,
                        "at": convs[m].started_at.isoformat(),
                        "channel": convs[m].channel,
                    }
                    for m in members
                ],
            }
        )
    out.sort(key=lambda c: (-c["conversations"], c["first_seen"]))
    return out
