"""Thread-safe offline local scene registry and JSON persistence for Phase 5."""

import json
from pathlib import Path
import re
import threading

try:
    from .structure_models import BuildingScene
except ImportError:
    from structure_models import BuildingScene

SCENE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


class SceneNotFoundError(FileNotFoundError):
    """Raised when a requested scene_id does not exist in the local store."""


class InvalidSceneIdError(ValueError):
    """Raised when a scene_id contains disallowed characters or path segments."""


class LocalStructureStore:
    """Thread-safe in-memory + local JSON file store for BuildingScene objects."""

    def __init__(self, storage_dir: Path | str | None = None) -> None:
        self._lock = threading.RLock()
        self._cache: dict[str, BuildingScene] = {}
        self._storage_dir = (
            Path(storage_dir)
            if storage_dir is not None
            else (Path(__file__).resolve().parent / "generated_structures")
        )

    @staticmethod
    def validate_scene_id(scene_id: str) -> str:
        """Ensure scene_id is a safe alphanumeric/underscore/hyphen identifier."""
        if not SCENE_ID_PATTERN.fullmatch(scene_id):
            raise InvalidSceneIdError(
                "scene_id must contain only letters, digits, underscores, and hyphens."
            )
        return scene_id

    def _scene_path(self, scene_id: str) -> Path:
        safe_id = self.validate_scene_id(scene_id)
        return self._storage_dir / f"{safe_id}.json"

    def save_scene(self, scene: BuildingScene) -> BuildingScene:
        """Persist a BuildingScene in memory and on disk atomically under a lock."""
        safe_id = self.validate_scene_id(scene.scene_id)
        with self._lock:
            self._storage_dir.mkdir(parents=True, exist_ok=True)
            target_path = self._scene_path(safe_id)
            tmp_path = target_path.with_suffix(".json.tmp")
            tmp_path.write_text(scene.model_dump_json(indent=2), encoding="utf-8")
            tmp_path.replace(target_path)
            stored = scene.model_copy(deep=True)
            self._cache[safe_id] = stored
            return stored.model_copy(deep=True)

    def get_scene(self, scene_id: str) -> BuildingScene:
        """Load a BuildingScene from memory or disk, raising SceneNotFoundError if absent."""
        safe_id = self.validate_scene_id(scene_id)
        with self._lock:
            if safe_id in self._cache:
                return self._cache[safe_id].model_copy(deep=True)

            target_path = self._scene_path(safe_id)
            if not target_path.is_file():
                raise SceneNotFoundError(f"Structure scene '{safe_id}' was not found.")

            raw = json.loads(target_path.read_text(encoding="utf-8"))
            loaded = BuildingScene.model_validate(raw)
            self._cache[safe_id] = loaded
            return loaded.model_copy(deep=True)

    def delete_scene(self, scene_id: str) -> None:
        """Remove a scene from memory and disk if present (helpful in tests)."""
        safe_id = self.validate_scene_id(scene_id)
        with self._lock:
            self._cache.pop(safe_id, None)
            target_path = self._scene_path(safe_id)
            if target_path.is_file():
                target_path.unlink()


# Module-level shared store used by FastAPI routes
default_structure_store = LocalStructureStore()
