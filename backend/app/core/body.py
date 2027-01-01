"""Keeps requests small, because the server does not have much memory."""

import asyncio

from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.security.utils import get_authorization_scheme_param
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.auth import check_token

# In bytes. The largest thing that the website sends is a photo or the text of a long file.
LARGEST_BODY = 3 * 1024 * 1024
# More than this is only read from people who have signed in.
SMALL_BODY = 64 * 1024
# For all requests together whose bodies are in memory. Small ones always get through.
MOST_AT_ONCE = 80 * 1024 * 1024
# In seconds, for a whole body. Phones with a bad connection need a while for a photo.
LONGEST_WAIT = 120


class BodyLimit:
    """Stops reading a request that is too large, too slow, or from a stranger.

    It counts what really arrives. A request can say that it is small, or not say anything.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.in_memory = 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        arrived = held = 0
        is_known = is_complete = False
        give_up_at = asyncio.get_running_loop().time() + LONGEST_WAIT

        async def receive_a_little() -> Message:
            nonlocal arrived, held, is_known, is_complete
            if is_complete:
                # From here on, this only waits for the browser to leave.
                return await receive()
            try:
                async with asyncio.timeout_at(give_up_at):
                    message = await receive()
            except TimeoutError:
                raise HTTPException(
                    408, {"code": "too_slow", "message": "This took too long to arrive."}
                ) from None
            is_complete = not message.get("more_body", False)
            size = len(message.get("body", b""))
            arrived += size
            held += size
            self.in_memory += size
            if arrived > LARGEST_BODY:
                raise HTTPException(
                    413, {"code": "too_large", "message": "This is too large to be sent."}
                )
            if arrived > SMALL_BODY:
                if not is_known:
                    await check_sender(scope)
                    is_known = True
                if self.in_memory > MOST_AT_ONCE:
                    raise HTTPException(
                        503, {"code": "busy", "message": "There is too much to do right now."}
                    )
            return message

        def let_go() -> None:
            nonlocal held
            self.in_memory -= held
            held = 0

        async def send_and_let_go(message: Message) -> None:
            # Whoever replies has read the body and does not need it any more.
            let_go()
            await send(message)

        try:
            await self.app(scope, receive_a_little, send_and_let_go)
        finally:
            let_go()


async def check_sender(scope: Scope) -> None:
    """Refuse a request without a valid token, in the same way as every part of the API."""
    header = Headers(scope=scope).get("Authorization")
    scheme, token = get_authorization_scheme_param(header)
    await run_in_threadpool(check_token, token if scheme.lower() == "bearer" else "")
