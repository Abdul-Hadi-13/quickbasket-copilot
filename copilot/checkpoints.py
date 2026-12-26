"""Checkpoint saver that keeps LangGraph chat state in the project repository."""

from __future__ import annotations

import inspect
import json
import threading
from collections import defaultdict
from typing import Any, Sequence

from langgraph.checkpoint.base import (
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    RunnableConfig,
)
from langgraph.checkpoint.memory import InMemorySaver

_BYTES_TAG = "__qb_bytes__"
_TUPLE_TAG = "__qb_tuple__"
_KEY_PREFIX = "__qb_key__:"
_STATE_KEYS = (
    "storage",
    "writes",
    "blobs",
    "transcripts",
    "transcript_entries",
)


def _supports_state_key(repository: Any) -> bool:
    """Return True when a repository accepts an explicit checkpoint state key."""
    try:
        return "key" in inspect.signature(repository.save_checkpoints).parameters
    except (AttributeError, TypeError, ValueError):
        return False


def _encode(value: Any) -> Any:
    """Turn bytes and tuples into JSON-safe values."""
    if isinstance(value, bytes):
        return {_BYTES_TAG: value.hex()}
    if isinstance(value, tuple):
        return {_TUPLE_TAG: [_encode(item) for item in value]}
    if isinstance(value, list):
        return [_encode(item) for item in value]
    if isinstance(value, dict):
        return {_encode_key(key): _encode(item) for key, item in value.items()}
    return value


def _encode_key(key: Any) -> Any:
    """Keep string keys as-is and encode tuple/version keys with a prefix."""
    if isinstance(key, str):
        return key
    return _KEY_PREFIX + json.dumps(_encode(key), separators=(",", ":"))


def _decode(value: Any) -> Any:
    """Rebuild bytes, tuples, and dictionary keys from JSON-safe values."""
    if isinstance(value, dict):
        if _BYTES_TAG in value:
            return bytes.fromhex(value[_BYTES_TAG])
        if _TUPLE_TAG in value:
            return tuple(_decode(item) for item in value[_TUPLE_TAG])
        return {_decode_key(key): _decode(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_decode(item) for item in value]
    return value


def _decode_key(key: Any) -> Any:
    """Decode a prefixed dictionary key back into its original value."""
    if isinstance(key, str) and key.startswith(_KEY_PREFIX):
        return _decode(json.loads(key[len(_KEY_PREFIX) :]))
    return key


def _saver_state(saver: InMemorySaver) -> dict[str, Any]:
    """Read the in-memory saver's state as a JSON-safe dictionary."""
    return {key: _encode(dict(getattr(saver, key))) for key in _STATE_KEYS}


class PersistentCheckpointer(InMemorySaver):
    """In-memory checkpointer that mirrors its state into a repository."""

    def __init__(self, repository: Any, key: str = "main") -> None:
        """Load any saved checkpoint state before the agent starts a run."""
        super().__init__()
        self.repository = repository
        self._key = key
        self._lock = threading.RLock()
        saved = repository.load_checkpoints(key) if _supports_state_key(repository) else repository.load_checkpoints()
        self._restore(saved or {})

    def _restore(self, state: dict[str, Any]) -> None:
        """Rebuild the saver's internal dictionaries from stored state."""
        storage = _decode(state.get("storage", {}))
        self.storage = defaultdict(lambda: defaultdict(dict))
        for thread_id, namespaces in storage.items():
            for namespace, checkpoints in namespaces.items():
                self.storage[thread_id][namespace] = checkpoints
        self.writes = defaultdict(dict, _decode(state.get("writes", {})))
        self.blobs = _decode(state.get("blobs", {}))
        self.transcripts = _decode(state.get("transcripts", {}))
        self.transcript_entries = _decode(state.get("transcript_entries", {}))

    def _persist(self) -> None:
        """Write the current checkpoint state to the repository."""
        state = _saver_state(self)
        if _supports_state_key(self.repository):
            self.repository.save_checkpoints(state, self._key)
        else:
            self.repository.save_checkpoints(state)

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        """Save a checkpoint in memory and in the repository."""
        with self._lock:
            result = super().put(config, checkpoint, metadata, new_versions)
            self._persist()
            return result

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        """Save task writes in memory and in the repository."""
        with self._lock:
            result = super().put_writes(config, writes, task_id, task_path)
            self._persist()
            return result

    def delete_thread(self, thread_id: str) -> None:
        """Delete a thread from memory and from the repository."""
        with self._lock:
            super().delete_thread(thread_id)
            self._persist()
