import pytest

from src.core.events import Macro
from src.storage.macros import MacroStorage


def test_find_macro_by_id(tmp_path):
    storage = MacroStorage(tmp_path)
    macro = Macro(duration=1.0, events=[])
    path = storage.save(macro)

    assert storage.find_by_id(macro.id) == path


def test_rename_preserves_id(tmp_path):
    storage = MacroStorage(tmp_path)
    macro = Macro(duration=1.0, events=[])
    path = storage.save(macro)

    renamed = storage.rename(path, "Test macro")

    assert not path.exists()
    assert renamed.exists()
    assert storage.load(renamed).id == macro.id
    assert storage.find_by_id(macro.id) == renamed


def test_delete_macro(tmp_path):
    storage = MacroStorage(tmp_path)
    macro = Macro(duration=1.0, events=[])
    path = storage.save(macro)

    storage.delete(path)

    assert not path.exists()
    assert storage.find_by_id(macro.id) is None


@pytest.mark.parametrize(
    "name",
    ["", "../escape", "CON", "NUL", "bad:name", "bad*name"],
)
def test_invalid_names(tmp_path, name):
    storage = MacroStorage(tmp_path)
    path = storage.save(Macro(duration=1.0, events=[]))

    with pytest.raises(ValueError):
        storage.rename(path, name)

    assert path.exists()


def test_rename_does_not_overwrite(tmp_path):
    storage = MacroStorage(tmp_path)
    first = storage.save(Macro(duration=1.0, events=[]))
    second = storage.save(Macro(duration=2.0, events=[]))

    with pytest.raises(FileExistsError):
        storage.rename(first, second.stem)

    assert first.exists()
    assert second.exists()


def test_skip_corrupted_macro(tmp_path):
    storage = MacroStorage(tmp_path)
    macro = Macro(duration=1.0, events=[])
    path = storage.save(macro)

    (tmp_path / "broken.json").write_text(
        "invalid json", encoding="utf-8"
    )

    assert storage.find_by_id(macro.id) == path
