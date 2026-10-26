"""Untrusted entry corrections; these are never knowledge facts."""

from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator


class FeedbackContent(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: Literal[1] = 1
    content: str = Field(min_length=1, max_length=4000)
    reference_urls: list[str] = Field(default_factory=list, max_length=3)

    @field_validator("content")
    @classmethod
    def validate_unicode(cls, value: str) -> str:
        if any(0xD800 <= ord(char) <= 0xDFFF for char in value):
            raise ValueError("text must contain valid Unicode code points")
        return value

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        if not value.strip() or "\x00" in value:
            raise ValueError("content must contain text")
        return value

    @field_validator("reference_urls")
    @classmethod
    def validate_urls(cls, values: list[str]) -> list[str]:
        if sum(map(len, values)) > 2048:
            raise ValueError("reference URLs exceed the limit")
        for value in values:
            if any(0xD800 <= ord(char) <= 0xDFFF for char in value):
                raise ValueError("reference URLs must contain valid Unicode")
            url = urlsplit(value)
            if (url.scheme not in {"http", "https"} or not url.hostname
                    or url.username or url.password or any(c.isspace() for c in value)):
                raise ValueError("reference URLs must be HTTP(S) text")
            _ = url.port
        return values


class EntryFeedback(FeedbackContent):
    entity_id: str = Field(min_length=1, max_length=256)
    build_id: str = Field(min_length=1, max_length=128)

    @field_validator("entity_id", "build_id")
    @classmethod
    def validate_identifiers(cls, value: str) -> str:
        return cls.validate_unicode(value)


class SiteFeedback(FeedbackContent):
    feedback_type: Literal["site"] = "site"
    category: Literal["problem", "suggestion", "data"]
