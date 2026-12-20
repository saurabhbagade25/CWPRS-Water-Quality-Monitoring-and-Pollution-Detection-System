from pathlib import Path
from . import config


class LocalStorage:
    """Development storage adapter; use a cloud adapter in production."""
    def __init__(self):
        self.root = Path(config.MEDIA_DIR).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def upload(self, key: str, content: bytes) -> str:
        target = (self.root / key).resolve()
        if self.root not in target.parents:
            raise ValueError("Invalid storage key")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return key

    def path(self, key: str) -> str:
        target = (self.root / key).resolve()
        if self.root not in target.parents:
            raise ValueError("Invalid storage key")
        return str(target)

    def exists(self, key: str) -> bool:
        return Path(self.path(key)).is_file()

    def get_url(self, key: str, base_url: str = "/media/") -> str:
        return base_url.rstrip("/") + "/" + key

    def delete(self, key: str) -> None:
        path = Path(self.path(key))
        if path.is_file():
            path.unlink()


storage = LocalStorage()
