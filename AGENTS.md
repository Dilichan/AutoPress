# Macro Recorder

## Platform
- Windows 10/11 x64 only.
- Python 3.12.
- PySide6 Essentials.
- UI must be written in Python code.

## Architecture
- core: recording, playback and event models.
- backends: Windows input integration.
- storage: macros and settings.
- ui: windows, overlay and system tray.
- tests: automated tests.
- legacy: original implementation.

## Development rules
- Keep UI independent from business logic.
- Use type annotations.
- Avoid unnecessary dependencies.
- Preserve backward compatibility with saved macros.
- Use versioned JSON schemas.
- Never execute code from macro files.
- Keep recordings local and private.
- Recording must require explicit user activation.
- Provide emergency playback cancellation.
- Release held keys and buttons after playback.
- Use RustDesk only as a technical reference for reliability.
- Review third-party licenses before reusing code.
- Do not modify Windows security settings.
- Do not implement detection evasion.
- Do not introduce kernel drivers without explicit approval.
- Run tests and lint checks before committing.

## Distribution
- Standalone Windows executable.
- No installed Python required.
- No internet connection required.
- No mandatory administrator privileges.

## Git
- Main branch: main.
- Use descriptive commits.
- Never commit recordings or local settings.
