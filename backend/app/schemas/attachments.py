"""What the website sends and hears about attachments."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.core.jpeg import Jpeg
from app.links.addresses import LONGEST_ADDRESS, BadAddress, read_address
from app.schemas.text import Name, Text

Kind = Literal["photo", "file", "link"]
Address = Annotated[Text, Field(max_length=LONGEST_ADDRESS)]


class NewAttachment(BaseModel):
    """A photo, or the text of a file or a page. The browser has already read it."""

    kind: Kind
    name: Name
    address: Address | None = None
    text: Annotated[Text, Field(max_length=200_000)] | None = None
    photo: Annotated[Jpeg, Field(max_length=1536 * 1024)] | None = None
    is_cut: bool = False

    @model_validator(mode="after")
    def check_parts(self) -> Self:
        """Every kind needs parts of its own, and has no others."""
        if (self.photo is not None) != (self.kind == "photo"):
            raise ValueError("A photo needs a photo, and nothing else has one.")
        if (self.text is not None) != (self.kind != "photo"):
            raise ValueError("A file and a link need a text, and a photo has none.")
        if (self.address is not None) != (self.kind == "link"):
            raise ValueError("A link needs an address, and nothing else has one.")
        if self.address is not None:
            try:
                # The website makes a link out of it, so it must not be "javascript:", for example.
                read_address(self.address)
            except BadAddress as error:
                raise ValueError("This is not the address of a web page.") from error
        return self


class AttachmentSummary(BaseModel):
    """An attachment without what is in it."""

    id: UUID
    kind: Kind
    name: str
    address: str | None
    is_cut: bool
