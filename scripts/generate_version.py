from pathlib import Path

from src.version import APP_DESCRIPTION, APP_NAME, APP_VERSION


def main() -> None:
    version = tuple(int(part) for part in APP_VERSION.split("."))
    version = (*version, 0)

    content = f"""
VSVersionInfo(
    ffi=FixedFileInfo(
        filevers={version},
        prodvers={version},
        mask=0x3f,
        flags=0x0,
        OS=0x40004,
        fileType=0x1,
        subtype=0x0,
        date=(0, 0)
    ),
    kids=[
        StringFileInfo([
            StringTable(
                '040904B0',
                [
                    StringStruct('FileDescription', {APP_DESCRIPTION!r}),
                    StringStruct('FileVersion', {APP_VERSION!r}),
                    StringStruct('InternalName', {APP_NAME!r}),
                    StringStruct('OriginalFilename', 'AutoPress.exe'),
                    StringStruct('ProductName', {APP_NAME!r}),
                    StringStruct('ProductVersion', {APP_VERSION!r})
                ]
            )
        ]),
        VarFileInfo([
            VarStruct('Translation', [1033, 1200])
        ])
    ]
)
"""

    target = Path("build/version_info.txt")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content.strip(), encoding="utf-8")

    print(f"Version metadata generated: {APP_VERSION}")


if __name__ == "__main__":
    main()
