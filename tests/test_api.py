import pytest
from fastapi.testclient import TestClient

from baitline.api.app import create_app

AUTH = {"Authorization": "Bearer test-token-0123456789"}
LINES = [
    "This is Kevin from Microsoft technical support, your computer has a virus.",
    "Go to www.fix-pc-now.example and call 212 555 0143",
    "Are you listening to me?",
]


@pytest.fixture
def client(make_settings):
    with TestClient(
        create_app(make_settings(legal_checklist_confirmed=True, public_stats_enabled=True))
    ) as c:
        yield c


def talk(c, session="sess1"):
    out = [
        c.post("/api/simulator", json={"session": session, "text": t}, headers=AUTH).json()
        for t in LINES
    ]
    return out[-1]["conversation"]


def test_every_operator_route_needs_the_token(client):
    spec = client.get("/openapi.json").json()["paths"]
    checked = 0
    for path, methods in spec.items():
        if not path.startswith("/api"):
            continue
        for m in methods:
            url = (
                path.replace("{ident}", "1")
                .replace("{fmt}", "json")
                .replace("{action}", "screen")
                .replace("{body_id}", "x")
            )
            assert client.request(m, url).status_code == 401, (m, path)
            assert (
                client.request(m, url, headers={"Authorization": "Bearer wrong"}).status_code == 401
            )
            checked += 1
    assert checked > 25


def test_no_admin_token_means_no_access(make_settings):
    with TestClient(create_app(make_settings(admin_token=None))) as c:
        assert c.get("/api/overview", headers=AUTH).status_code == 503


def test_operator_flow(client):
    ident = talk(client)
    d = client.get(f"/api/conversations/{ident}", headers=AUTH).json()
    assert d["report"]["impersonated"] == "Microsoft" and len(d["transcript"]) == 6 and d["moments"]
    assert client.get("/api/conversations", headers=AUTH).json()[0]["id"] == ident
    assert client.get("/api/overview", headers=AUTH).json()["active"] == 1
    t = client.get(f"/api/conversations/{ident}/template/uk-report-fraud", headers=AUTH)
    assert "Report Fraud" in t.text
    clip = {"start": 0, "end": 5}
    assert (
        client.post(f"/api/conversations/{ident}/clips", json=clip, headers=AUTH).status_code == 409
    )
    client.post(f"/api/conversations/{ident}/review", json={"verdict": "scam"}, headers=AUTH)
    r = client.post(f"/api/conversations/{ident}/clips", json=clip, headers=AUTH)
    assert r.status_code == 200, r.text
    f = client.get(f"/api/clips/{r.json()['id']}/file", headers=AUTH)
    assert f.content[:4] == b"\x89PNG"
    assert client.post(f"/api/conversations/{ident}/end", headers=AUTH).json()["ended"]
    assert client.delete(f"/api/conversations/{ident}", headers=AUTH).status_code == 200
    assert client.get("/api/indicators", headers=AUTH).json() == []


def test_review_and_exports(client):
    talk(client)
    queue = client.get("/api/indicators?status=queue", headers=AUTH).json()
    dom = next(i for i in queue if i["type"] == "domain")
    assert dom["evidence"][0]["quote"]
    assert client.get("/api/export/feed.json", headers=AUTH).json()["indicators"] == []
    client.post(
        f"/api/indicators/{dom['id']}/review",
        json={"approve": True, "reviewer": "ann"},
        headers=AUTH,
    )
    assert (
        client.get("/api/export/feed.json", headers=AUTH).json()["indicators"][0]["value"]
        == "fix-pc-now.example"
    )
    r = client.post(
        "/api/recipients",
        json={"name": "Bank", "kind": "bank", "contact": "a@b.example"},
        headers=AUTH,
    ).json()
    b = client.get("/trusted/bundle", headers={"Authorization": f"Bearer {r['token']}"})
    assert b.json()["payload"]["recipient"]["name"] == "Bank"
    client.delete(f"/api/recipients/{r['id']}", headers=AUTH)
    assert (
        client.get("/trusted/bundle", headers={"Authorization": f"Bearer {r['token']}"}).status_code
        == 401
    )
    assert client.get("/trusted/bundle").status_code == 401
    actions = {a["action"] for a in client.get("/api/audit", headers=AUTH).json()}
    assert {"review", "trusted_export", "recipient_added", "feed_export"} <= actions


def test_public_pages(client):
    assert client.get("/public/feed.json").status_code == 404  # off by default
    assert client.get("/public/stats.json").json()["conversations"] == 0
    assert "Top scam types" in client.get("/public").text
    assert client.get("/c/abc").status_code == 404


def test_canary_links(make_settings):
    with TestClient(
        create_app(make_settings(canary_links_enabled=True, legal_checklist_confirmed=True))
    ) as c:
        ident = talk(c)
        import re

        from baitline.canary import make_wallet

        assert c.get("/c/unknown").status_code == 404

        # find this conversation's token through the wallet it is stored with
        async def token():
            from sqlalchemy import select

            from baitline.db import CanaryToken

            async with c.app.state.db.session() as s:
                return await s.scalar(
                    select(CanaryToken.token).where(CanaryToken.conversation_id == ident)
                )

        t = c.portal.call(token)
        assert re.fullmatch(r"[a-z2-9]{8}", t) and make_wallet
        assert c.get(f"/c/{t}", headers={"User-Agent": "curl"}).status_code == 200
        (hit,) = c.get("/api/canary-hits", headers=AUTH).json()
        assert hit["conversation"] == ident and hit["user_agent"] == "curl"


def test_kill_switch_over_http(client):
    talk(client)
    r = client.post("/api/kill-switch", json={"on": True}, headers=AUTH).json()
    assert r == {"kill_switch": True, "ended": 1}
    assert client.post(
        "/api/simulator", json={"session": "sess2", "text": "hi"}, headers=AUTH
    ).json() == {"reply": None}


def test_settings_show_no_secrets(make_settings):
    s = make_settings(
        telegram_bot_token=None, twilio_auth_token="VERYSECRET", llm_api_key="VERYSECRET"
    )
    with TestClient(create_app(s)) as c:
        r = c.get("/api/settings", headers=AUTH)
        assert "VERYSECRET" not in r.text and "test-token" not in r.text
        rows = {x["provider"]: x for x in r.json()["channels"]}
        assert not rows["telnyx"]["in_character"] and rows["simulator"]["in_character"]


def test_persona_editor(make_settings, tmp_path):
    import shutil

    from baitline.config import content_dir

    folder = tmp_path / "personas"
    shutil.copytree(content_dir("personas"), folder)
    with TestClient(create_app(make_settings(personas_dir=folder))) as c:
        p = next(x for x in c.get("/api/personas", headers=AUTH).json() if x["id"] == "margaret")
        p["age"] = 75
        assert c.put("/api/personas/margaret", json=p, headers=AUTH).status_code == 200
        assert "age: 75" in (folder / "margaret.yaml").read_text()
        assert (
            c.put("/api/personas/margaret", json={**p, "id": "../x"}, headers=AUTH).status_code
            == 422
        )
