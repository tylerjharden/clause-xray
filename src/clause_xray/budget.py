from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Budget:
    window_tokens: int
    far_tokens: int
    dfars_tokens: int
    solicitation_tokens: int

    @property
    def loaded_tokens(self) -> int:
        return self.far_tokens + self.dfars_tokens + self.solicitation_tokens

    @property
    def headroom_tokens(self) -> int:
        return self.window_tokens - self.loaded_tokens


def load_budget(path: Path) -> Budget:
    raw = json.loads(path.read_text())
    budget = Budget(
        window_tokens=raw["window_tokens"],
        far_tokens=raw["far_tokens"],
        dfars_tokens=raw["dfars_tokens"],
        solicitation_tokens=raw["solicitation_tokens"],
    )
    if budget.headroom_tokens < 0:
        raise ValueError("planning loads exceed the context window")
    if budget.loaded_tokens != budget.far_tokens + budget.dfars_tokens + budget.solicitation_tokens:
        raise ValueError("loaded token sum")
    return budget
