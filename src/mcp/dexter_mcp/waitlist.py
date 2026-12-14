import json
from collections.abc import Callable
from pathlib import Path

import anyio
import httpx

from dexter_mcp.config import (
    EMPTY_FIELD,
    JOIN_CHOICE,
    WAITLIST_FORM,
    WAITLIST_OFFER_FORM,
    WAITLIST_OFFER_TEXT,
    WAITLIST_TEXT,
    WAITLIST_TIMEOUT_S,
    WAITLIST_URL,
)
from dexter_mcp.forms import Ask, with_note

USAGE_FILE = "usage.json"

JoinWaitlist = Callable[[str, str, str], None]


class Usage:
    def __init__(self, folder: Path) -> None:
        self.path = folder / USAGE_FILE

    def load(self) -> tuple[int, bool]:
        if not self.path.exists():
            return 0, False
        try:
            fields = json.loads(self.path.read_text())
            played, settled = fields["pointers_played"], fields["waitlist_settled"]
        except (ValueError, KeyError, TypeError) as error:
            raise ValueError(f"The usage file {self.path} is broken: {error!r}.") from error
        if not isinstance(played, int) or isinstance(played, bool) or not isinstance(settled, bool):
            raise ValueError(f"The usage file {self.path} is broken: {fields!r}.")
        return played, settled

    def pointers_played(self) -> int:
        return self.load()[0]

    def waitlist_settled(self) -> bool:
        return self.load()[1]

    def add_pointers(self, count: int) -> None:
        played, settled = self.load()
        self.write(played + count, settled=settled)

    def settle_waitlist(self) -> None:
        self.write(self.pointers_played(), settled=True)

    def write(self, played: int, *, settled: bool) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"pointers_played": played, "waitlist_settled": settled}))


class WaitlistError(Exception):
    pass


def join_waitlist(name: str, work_email: str, use_case: str, transport: httpx.BaseTransport | None = None) -> None:
    payload = {"name": name, "work_email": work_email, "use_case": use_case}
    try:
        with httpx.Client(timeout=WAITLIST_TIMEOUT_S, transport=transport) as client:
            response = client.post(WAITLIST_URL, json=payload)
    except httpx.HTTPError as error:
        raise WaitlistError("The waitlist did not answer. Check your network and try again.") from error
    if response.is_success:
        return
    try:
        message = response.json()["error"]
    except (ValueError, KeyError, TypeError) as error:
        raise WaitlistError(f"The waitlist answered with status {response.status_code}.") from error
    raise WaitlistError(str(message))


async def ask_to_join(ask: Ask, join: JoinWaitlist) -> str:
    note = None
    while True:
        answer = await ask(with_note(note, WAITLIST_TEXT), WAITLIST_FORM)
        name, email, use_case = (answer[field].strip() for field in ("name", "work_email", "use_case"))
        if not (name and email and use_case):
            note = EMPTY_FIELD
            continue
        try:
            await anyio.to_thread.run_sync(join, name, email, use_case)
        except WaitlistError as error:
            note = str(error)
            continue
        return email


async def offer_waitlist(ask: Ask, join: JoinWaitlist) -> str | None:
    answer = await ask(WAITLIST_OFFER_TEXT, WAITLIST_OFFER_FORM)
    if answer["waitlist"] != JOIN_CHOICE:
        return None
    return await ask_to_join(ask, join)
