"""每用户/全局并发运行限制。"""

import threading
from dataclasses import dataclass


@dataclass
class Lease:
    limiter: "RunLimiter"
    user_id: str
    released: bool = False

    def release(self) -> None:
        if not self.released:
            self.limiter._release(self.user_id)
            self.released = True


class RunLimiter:
    def __init__(self, per_user: int, global_limit: int) -> None:
        self.per_user = per_user
        self.global_limit = global_limit
        self._lock = threading.Lock()
        self._per_user: dict[str, int] = {}
        self._global = 0

    def try_acquire(self, user_id: str) -> Lease | None:
        with self._lock:
            if self._global >= self.global_limit:
                return None
            if self._per_user.get(user_id, 0) >= self.per_user:
                return None
            self._global += 1
            self._per_user[user_id] = self._per_user.get(user_id, 0) + 1
            return Lease(self, user_id)

    def _release(self, user_id: str) -> None:
        with self._lock:
            self._global = max(0, self._global - 1)
            count = self._per_user.get(user_id, 0) - 1
            if count <= 0:
                self._per_user.pop(user_id, None)
            else:
                self._per_user[user_id] = count
