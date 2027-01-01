"""Photos, files and pages that the user adds to a question."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Response

from app.core.auth import CurrentUser
from app.db.attachments import delete_unsent, read_photo, save_attachment
from app.db.models import Attachment
from app.db.session import SessionDep
from app.schemas.attachments import AttachmentSummary, NewAttachment

router = APIRouter(prefix="/api/attachments", tags=["attachments"])


def attachment_not_found() -> HTTPException:
    """The same reply for a missing one and for someone else's, so it gives nothing away."""
    return HTTPException(
        404, {"code": "attachment_not_found", "message": "You have no such attachment."}
    )


def storage_full() -> HTTPException:
    return HTTPException(
        413, {"code": "storage_full", "message": "There is no room left for your chats and files."}
    )


@router.post("", status_code=201, response_model=AttachmentSummary)
async def create_attachment(
    attachment: NewAttachment, user: CurrentUser, session: SessionDep
) -> Attachment:
    """Save something for a question that the user is still writing."""
    saved = await save_attachment(session, user, attachment)
    if saved is None:
        raise storage_full()
    return saved


@router.delete("/{attachment_id}", status_code=204)
async def delete_attachment(attachment_id: UUID, user: CurrentUser, session: SessionDep) -> None:
    """Take something away again, before the question is sent."""
    if not await delete_unsent(session, user, attachment_id):
        raise attachment_not_found()


@router.get("/{attachment_id}/photo", response_class=Response)
async def show_photo(attachment_id: UUID, user: CurrentUser, session: SessionDep) -> Response:
    """Send a photo back to the user who added it."""
    photo = await read_photo(session, user, attachment_id)
    if photo is None:
        raise attachment_not_found()
    return Response(
        photo,
        media_type="image/jpeg",
        # Nobody else who uses this browser should find it, and it is never anything but a photo.
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )
