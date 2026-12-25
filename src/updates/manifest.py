from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.updates.versioning import parse_version


class UpdateManifest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
    )

    schema_version: Literal[1] = 1
    application: Literal["AutoPress"] = "AutoPress"
    platform: Literal["windows-x64"] = "windows-x64"
    version: str
    filename: Literal["AutoPress.exe"] = "AutoPress.exe"
    size: int = Field(gt=0, le=200 * 1024 * 1024)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @field_validator("version")
    @classmethod
    def validate_version(cls, value: str) -> str:
        normalized = ".".join(str(part) for part in parse_version(value))

        if value != normalized:
            raise ValueError("Version must use canonical format")

        return value
