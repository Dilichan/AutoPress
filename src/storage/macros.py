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

    def find_by_id(self, macro_id: str) -> Path | None:
        for path in self.list_macros():
            try:
                if self.load(path).id == macro_id:
                    return path
            except (OSError, ValueError):
                continue

        return None

    def rename(self, path: Path, name: str) -> Path:
        name = name.strip()

        if name.lower().endswith(".json"):
            name = name[:-5]

        if not name or name.endswith((".", " ")):
            raise ValueError("Invalid file name")

        if any(char in name for char in '<>:"/\\|?*'):
            raise ValueError("Invalid characters in file name")

        if any(ord(char) < 32 for char in name):
            raise ValueError("Invalid characters in file name")

        reserved = {
            "CON", "PRN", "AUX", "NUL",
            *(f"COM{i}" for i in range(1, 10)),
            *(f"LPT{i}" for i in range(1, 10)),
        }

        if name.split(".")[0].upper() in reserved:
            raise ValueError("Reserved Windows file name")

        if path.resolve().parent != self.directory.resolve():
            raise ValueError("Invalid macro path")

        target = self.directory / f"{name}.json"

        if target == path:
            return path

        if target.exists():
            raise FileExistsError("A macro with this name already exists")

        path.rename(target)
        return target

    def delete(self, path: Path) -> None:
        if path.resolve().parent != self.directory.resolve():
            raise ValueError("Invalid macro path")

        path.unlink()
