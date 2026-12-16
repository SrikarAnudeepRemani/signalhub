"""Who the Teams bot answers: only the person whose Microsoft account is signed in to that SignalHub account."""

from types import SimpleNamespace

from app.api import teams_bot
from app.core.services import connections, users
from app.core.util import utcnow
from tests.helpers import seed_connection

MINE, OTHER = "00000000-aaaa-4000-8000-000000000001", "00000000-bbbb-4000-8000-000000000002"


async def ask(text: str, *, email: str | None, account_id: str | None, member=None) -> str:
    sent = []

    async def send(message):
        sent.append(message)

    async def get(_id):
        return member

    activity = SimpleNamespace(
        text=text, conversation=SimpleNamespace(id="c1"), service_url="https://svc", entities=None,
        from_=SimpleNamespace(id="29:x", email=email, aad_object_id=account_id),
    )
    api = SimpleNamespace(conversations=SimpleNamespace(members=lambda _c: SimpleNamespace(get=get)))
    await teams_bot.handle_message(SimpleNamespace(activity=activity, send=send, api=api))
    return sent[-1]


async def test_one_greeting_when_teams_reports_the_installation_twice(ctx):
    sent = []

    async def send(message):
        sent.append(message)

    for chat in ("c-install", "c-install", "c-other"):
        await teams_bot.welcome(SimpleNamespace(activity=SimpleNamespace(conversation=SimpleNamespace(id=chat)), send=send))
    assert len(sent) == 2 and "SignalHub commands" in sent[0]


def test_status_reads_like_a_sentence():
    rows = [
        {"name": "Slack", "status": "connected", "accountLabel": "Team", "itemCount": 1, "lastEventAt": utcnow(), "avgLatencyMs": 1300},
        {"name": "Teams", "status": "connected", "accountLabel": "me@contoso.com", "itemCount": 0},
    ]
    text = teams_bot.render_status(rows)
    assert "Team · 1 item · last 0s ago · captured in 1.3 s" in text and "me@contoso.com · nothing captured yet" in text


async def test_an_unknown_person_is_sent_to_the_tab(ctx):
    assert "register with this work email" in await ask("status", email="new@contoso.com", account_id=MINE)


async def test_a_matching_address_alone_is_not_enough(ctx):
    """Someone registered with a colleague's address. The colleague's signals must not go to that account."""
    uid = (await users.register("colleague@contoso.com", "long-enough")).uid
    answer = await ask("connect slack", email="colleague@contoso.com", account_id=MINE)
    assert "need to know" in answer and "http" not in answer
    await seed_connection(uid, "outlook_mail", credentials={"ms_user_id": OTHER})  # signed in as somebody else
    assert "need to know" in await ask("status", email="colleague@contoso.com", account_id=MINE)
    assert await ctx.store.get_teams_ref(uid) is None  # and no captured item is announced there


async def test_the_signed_in_person_gets_answers(ctx):
    uid = (await users.register("me@contoso.com", "long-enough")).uid
    await seed_connection(uid, "outlook_mail", credentials={"ms_user_id": MINE})
    assert "Your SignalHub signals" in await ask("status", email="Me@Contoso.com", account_id=MINE)
    member = SimpleNamespace(email=None, user_principal_name="me@contoso.com", aad_object_id=MINE)
    assert "Your SignalHub signals" in await ask("status", email=None, account_id=None, member=member)
    await ctx.store.put_connection(uid, "outlook_mail", {"status": "error"})  # the bot is where people reconnect it
    assert "Your SignalHub signals" in await ask("status", email="me@contoso.com", account_id=MINE)
    await connections.disconnect(uid, "outlook_mail")
    assert "need to know" in await ask("status", email="me@contoso.com", account_id=MINE)
