import re

VERSION_PATTERN = re.compile(r"v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")


def parse_version(value: str) -> tuple[int, int, int]:
    match = VERSION_PATTERN.fullmatch(value.strip())

    if match is None:
        raise ValueError(f"Invalid stable version: {value}")

    return (
        int(match.group(1)),
        int(match.group(2)),
        int(match.group(3)),
    )


def is_newer(candidate: str, current: str) -> bool:
    return parse_version(candidate) > parse_version(current)
