"""Fetches web pages that users add to their questions."""

import asyncio
from uuid import UUID
from weakref import WeakValueDictionary

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel
from starlette.types import Receive, Scope, Send

from app.core.auth import CurrentUser
from app.links.addresses import BadAddress
from app.links.download import LinkError, Page, fetch_page

router = APIRouter(prefix="/api/links", tags=["attachments"])

# How many pages of one user can be in memory, from the start until they have been sent.
MOST_PER_USER = 2
# In bytes. A page is sent in pieces of this size.
PIECE = 65_536
# In seconds, for sending a whole page.
LONGEST_SENDING = 60

# Who has pages in memory. Python forgets a user as soon as there are none.
turns: WeakValueDictionary[UUID, asyncio.Semaphore] = WeakValueDictionary()

# What to tell the user, and with which status.
PROBLEMS = {
    "failed": (502, "The page could not be loaded."),
    "too_large": (413, "The page is too large."),
    "not_readable": (415, "There is no text at this address."),
}


class LinkRequest(BaseModel):
    """Body of a request for a web page."""

    address: str


class PageResponse(Response):
    """Sends a page as it is, no faster than the browser takes it."""

    def __init__(self, page: Page, turn: asyncio.Semaphore) -> None:
        super().__init__(
            page.content,
            # Never as what it is, so that no browser ever shows or runs it under this address.
            media_type="application/octet-stream",
            headers={
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "X-Page-Address": page.address,
                "X-Page-Type": page.type,
            },
        )
        self._turn = turn

    async def __call__(self, _scope: Scope, _receive: Receive, send: Send) -> None:
        start = {"type": "http.response.start", "status": 200, "headers": self.raw_headers}
        try:
            async with asyncio.timeout(LONGEST_SENDING):
                await send(start)
                # Before each piece, this waits until the browser has taken the ones before it. A
                # page in one piece would stay in memory for as long as somebody does not read it.
                for begin in range(0, len(self.body), PIECE):
                    piece = self.body[begin : begin + PIECE]
                    await send({"type": "http.response.body", "body": piece, "more_body": True})
                await send({"type": "http.response.body"})
        except TimeoutError:
            # The server hangs up on a reply that has no end.
            pass
        finally:
            self._turn.release()


@router.post("", response_class=Response)
async def read_link(request: LinkRequest, user: CurrentUser) -> Response:
    """Fetch a page as it is. The browser turns it into text."""
    turn = turns.setdefault(user.id, asyncio.Semaphore(MOST_PER_USER))
    await turn.acquire()
    try:
        return PageResponse(await load_page(request.address, user.id), turn)
    except BaseException:
        turn.release()
        raise


async def load_page(address: str, user_id: UUID) -> Page:
    try:
        return await fetch_page(address, user_id)
    except BadAddress:
        raise HTTPException(
            400, {"code": "bad_link", "message": "This is not the address of a public web page."}
        ) from None
    except LinkError as error:
        status, message = PROBLEMS[error.code]
        raise HTTPException(status, {"code": f"link_{error.code}", "message": message}) from None
