"""Caché simple en memoria, thread-safe, para resultados de la API de Canvas."""

import threading
from typing import Any, Hashable


class ThreadSafeCache:
    """Caché clave-valor con un lock para uso seguro desde varios hilos."""

    def __init__(self):
        self._store: dict[Hashable, Any] = {}
        self._lock = threading.Lock()

    def get(self, key: Hashable, default: Any = None) -> Any:
        with self._lock:
            return self._store.get(key, default)

    def __contains__(self, key: Hashable) -> bool:
        with self._lock:
            return key in self._store

    def set(self, key: Hashable, value: Any) -> None:
        with self._lock:
            self._store[key] = value

    def clear(self) -> None:
        with self._lock:
            self._store.clear()
