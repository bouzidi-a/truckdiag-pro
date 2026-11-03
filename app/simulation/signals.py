"""Signal models for simulated sensor values: constant, ramp, sine, random walk, step, follow another signal.

Every model is a pure function of the simulation time ``t`` (seconds since the scenario started), except the
random walk, which is deterministic for a given seed and sequence of evaluation times. That keeps scenario
replays reproducible: same scenario + seed + time steps → same values → same frames.
"""

from __future__ import annotations

import math
import random
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Constant(_Model):
    kind: Literal["constant"] = "constant"
    value: float


class Ramp(_Model):
    kind: Literal["ramp"] = "ramp"
    start: float
    end: float
    duration_s: float = Field(gt=0)
    delay_s: float = Field(default=0.0, ge=0)


class Sine(_Model):
    kind: Literal["sine"] = "sine"
    mean: float
    amplitude: float
    period_s: float = Field(gt=0)


class RandomWalk(_Model):
    kind: Literal["random_walk"] = "random_walk"
    start: float
    step: float = Field(gt=0)  # largest change per second
    minimum: float
    maximum: float


class Step(_Model):
    kind: Literal["step"] = "step"
    before: float
    after: float
    at_s: float = Field(ge=0)


class Follow(_Model):
    kind: Literal["follow"] = "follow"
    source: str
    factor: float = 1.0
    offset: float = 0.0


SignalModel = Annotated[Constant | Ramp | Sine | RandomWalk | Step | Follow, Field(discriminator="kind")]


class SignalSet:
    """Evaluates a dictionary of named models in dependency order."""

    def __init__(self, models: dict[str, SignalModel], seed: int = 0) -> None:
        self.models = dict(models)
        self._random = random.Random(seed)
        self._walk: dict[str, tuple[float, float]] = {}  # name -> (last t, last value)
        self._order = self._dependency_order()

    def _dependency_order(self) -> list[str]:
        order: list[str] = []
        visiting: set[str] = set()

        def visit(name: str) -> None:
            if name in order:
                return
            if name in visiting:
                raise ValueError(f"Signal {name!r} follows itself (cycle)")
            visiting.add(name)
            model = self.models[name]
            if isinstance(model, Follow):
                if model.source not in self.models:
                    raise ValueError(f"Signal {name!r} follows unknown signal {model.source!r}")
                visit(model.source)
            visiting.discard(name)
            order.append(name)

        for name in sorted(self.models):
            visit(name)
        return order

    def evaluate(self, t: float) -> dict[str, float]:
        values: dict[str, float] = {}
        for name in self._order:
            values[name] = self._value(name, self.models[name], t, values)
        return values

    def _value(self, name: str, model: SignalModel, t: float, values: dict[str, float]) -> float:
        if isinstance(model, Constant):
            return model.value
        if isinstance(model, Ramp):
            fraction = min(1.0, max(0.0, (t - model.delay_s) / model.duration_s))
            return model.start + (model.end - model.start) * fraction
        if isinstance(model, Sine):
            return model.mean + model.amplitude * math.sin(2 * math.pi * t / model.period_s)
        if isinstance(model, RandomWalk):
            last_t, last = self._walk.get(name, (t, model.start))
            change = self._random.uniform(-1.0, 1.0) * model.step * max(0.0, t - last_t)
            value = min(model.maximum, max(model.minimum, last + change))
            self._walk[name] = (t, value)
            return value
        if isinstance(model, Step):
            return model.after if t >= model.at_s else model.before
        assert isinstance(model, Follow)
        return values[model.source] * model.factor + model.offset
