from pathlib import PureWindowsPath

import win32file
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.updates.install_target import validate_install_handle
from src.updates.native_fs import validate_component
from src.updates.security import (
    UpdateSecurityError,
    validate_directory_handle,
)


class InstallIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    install_path: str = Field(min_length=1, max_length=32767)
    volume_serial: int = Field(ge=0, le=0xFFFFFFFF)
    directory_file_id: int = Field(ge=0, le=0xFFFFFFFFFFFFFFFF)

    @field_validator("install_path")
    @classmethod
    def validate_path(cls, value: str) -> str:
        path = PureWindowsPath(value)

        if (
            not path.is_absolute()
            or path.drive.startswith("\\")
            or ".." in path.parts
            or len(path.parts) < 3
            or path.name.lower() != "autopress.exe"
        ):
            raise ValueError("Invalid installation path")

        for component in path.parts[1:]:
            validate_component(component)

        return str(path)


def capture_install_identity(
    parent: int,
    install_path: str,
) -> InstallIdentity:
    validate_directory_handle(parent, strict=False)
    validate_install_handle(parent)

    information = win32file.GetFileInformationByHandle(parent)

    volume_serial = information[4] & 0xFFFFFFFF
    file_id = ((information[8] & 0xFFFFFFFF) << 32) | (information[9] & 0xFFFFFFFF)

    return InstallIdentity(
        install_path=install_path,
        volume_serial=volume_serial,
        directory_file_id=file_id,
    )


def verify_install_identity(
    parent: int,
    expected: InstallIdentity,
) -> None:
    actual = capture_install_identity(
        parent,
        expected.install_path,
    )

    if actual != expected:
        raise UpdateSecurityError("Installation directory identity mismatch")
