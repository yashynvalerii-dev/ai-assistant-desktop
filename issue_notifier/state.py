import json
import os
from pathlib import Path
import tempfile
from contextlib import contextmanager

from .client import MAX_BYTES, NotifierError, decode, empty_state, validate_state


@contextmanager
def state_lease(path: Path):
    """One visible CLI owns the checkpoint; stale locks need human inspection."""
    lock = path.with_suffix(".lock")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except OSError as error:
        raise NotifierError("Состояние занято/недоступно; проверьте другой экземпляр или stale lock вручную.") from error
    try:
        os.close(descriptor)
        yield
    finally:
        lock.unlink(missing_ok=True)


def load_state(path: Path):
    try:
        with path.open("rb") as source:
            return validate_state(decode(source.read(MAX_BYTES + 1)))
    except FileNotFoundError:
        return empty_state()
    except OSError as error:
        raise NotifierError("Не удалось прочитать локальное состояние.") from error


def save_state(path: Path, state):
    validate_state(state)
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".notifier-", suffix=".tmp", delete=False) as target:
            temporary = Path(target.name)
            json.dump(state, target, ensure_ascii=True)
            target.flush()
            os.fsync(target.fileno())
        os.replace(temporary, path)
    except OSError as error:
        raise NotifierError("Состояние не сохранено; результат не подтверждён.") from error
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
