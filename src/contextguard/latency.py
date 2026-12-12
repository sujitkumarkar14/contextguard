"""Stage-level latency instrumentation."""

from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass
class StageTimer:
    stages: dict[str, float] = field(default_factory=dict)
    _marks: dict[str, float] = field(default_factory=dict)

    def start(self, name: str) -> None:
        self._marks[name] = time.perf_counter()

    def stop(self, name: str) -> float:
        started = self._marks.pop(name, None)
        if started is None:
            return 0.0
        elapsed_ms = (time.perf_counter() - started) * 1000
        self.stages[name] = self.stages.get(name, 0.0) + elapsed_ms
        return elapsed_ms
