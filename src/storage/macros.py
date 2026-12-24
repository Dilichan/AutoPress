from pathlib import Path

from src.core.events import Macro


class MacroStorage:
    def __init__(self, directory: Path):
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)

    def save(self, macro: Macro) -> Path:
        timestamp = macro.created_at.astimezone().strftime(
            "%Y-%m-%d_%H-%M-%S"
        )
        duration = round(macro.duration, 2)
        name = f"{timestamp}_{duration}s_{macro.id[:8]}.json"
        path = self.directory / name
        temporary = path.with_suffix(".tmp")

        temporary.write_text(
            macro.model_dump_json(indent=2),
            encoding="utf-8",
        )
        temporary.replace(path)
        return path

    def load(self, path: Path) -> Macro:
        return Macro.model_validate_json(
            path.read_text(encoding="utf-8")
        )

    def list_macros(self) -> list[Path]:
        return sorted(
            self.directory.glob("*.json"),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
