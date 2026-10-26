"""Optional local static images; independent of search terms and game stats."""
from pydantic import BaseModel, ConfigDict, Field


class ImageResource(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    url: str = Field(pattern=r"^(?:/datasets/[a-z][a-z0-9-]{0,47})?/media/entry-images/ei-[0-9a-f]{16}/(?:thumb|detail)/[0-9]{5}\.webp$")
    width: int = Field(gt=0, le=4096)
    height: int = Field(gt=0, le=4096)


class EntryImageVariant(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    label: str = Field(min_length=1, max_length=40)
    thumbnail: ImageResource
    detail: ImageResource


class EntryImage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    thumbnail: ImageResource
    detail: ImageResource
    alternatives: tuple[EntryImageVariant, ...] = ()
