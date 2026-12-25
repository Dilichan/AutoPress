from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ReleaseAsset:
    name: str
    url: str
    size: int


@dataclass(frozen=True, slots=True)
class ReleaseInfo:
    version: str
    title: str
    notes: str
    executable: ReleaseAsset
    manifest: ReleaseAsset
    signature: ReleaseAsset
