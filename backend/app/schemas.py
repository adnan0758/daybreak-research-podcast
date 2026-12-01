import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator

VOICES = {"Kaveri", "Trupti", "Devika", "Pranav", "Shlok", "Girish"}


class Register(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=10, max_length=128)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value):
        if not value.strip():
            raise ValueError("Enter your name")
        return value.strip()

    @field_validator("email")
    @classmethod
    def clean_email(cls, value):
        value = value.strip().casefold()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Enter a valid email address")
        return value


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def clean_email(cls, value):
        return value.strip().casefold()


class BriefingFields(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    topic: str = Field(min_length=10, max_length=2000)
    daily_time: str = "08:00"
    timezone: str = "America/Los_Angeles"
    voice: str = "Kaveri"

    @field_validator("title", "topic")
    @classmethod
    def trim(cls, value):
        return value.strip()

    @field_validator("daily_time")
    @classmethod
    def valid_time(cls, value):
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
            raise ValueError("Use a daily time in HH:MM format")
        return value

    @field_validator("timezone")
    @classmethod
    def valid_zone(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Choose a valid IANA timezone") from None
        return value

    @field_validator("voice")
    @classmethod
    def valid_voice(cls, value):
        if value not in VOICES:
            raise ValueError("Choose one of the available English voices")
        return value


class BriefingUpdate(BaseModel):
    title: str | None = None
    topic: str | None = None
    daily_time: str | None = None
    timezone: str | None = None
    voice: str | None = None
    is_active: bool | None = None
