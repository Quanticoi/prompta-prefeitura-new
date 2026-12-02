"""Regras declarativas da política editorial, sem avaliação de código do usuário."""

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .policies import normalize, select


class Typed(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Condition(Typed):
    field: Literal["unit", "text", "title"]
    operator: Literal["contains", "equals", "absent"]
    value: str = Field(min_length=1, max_length=200)

    def matches(self, act):
        value = normalize(self.value)
        target = normalize(act.get(self.field, ""))
        if self.operator == "equals":
            return target == value
        included = " " + value + " " in " " + target + " "
        return not included if self.operator == "absent" else included


class BusinessRule(Typed):
    id: str = Field(min_length=1, max_length=100)
    priority: int = Field(ge=0, le=10000)
    match: Literal["all", "any", "not"]
    conditions: list[Condition] = Field(min_length=1, max_length=16)
    action: Literal["include", "exclude"]
    reason: str = Field(min_length=1, max_length=240)

    def applies(self, act):
        flags = [test.matches(act) for test in self.conditions]
        if self.match == "all":
            return all(flags)
        if self.match == "any":
            return any(flags)
        return not any(flags)


class Controls(Typed):
    max_model_chars: int = Field(default=45000, ge=1000, le=500000)
    max_model_calls: int = Field(default=100, ge=1, le=2000)
    mask_email: bool = True


class PolicyConfig(Typed):
    business: list[BusinessRule] = Field(default_factory=list, max_length=300)
    max_items: int | None = Field(default=None, ge=1, le=500)
    allow_empty: bool = False
    guardrails: Controls = Field(default_factory=Controls)

    @model_validator(mode="after")
    def unambiguous(self):
        if len({r.priority for r in self.business}) != len(self.business) or len(
            {r.id for r in self.business}
        ) != len(self.business):
            raise ValueError("Prioridades e IDs das regras terminais devem ser únicos")
        return self


def evaluate(journal, rules, config, act):
    result = select(
        journal, rules, " ".join(act.get(k, "") for k in ("title", "text", "unit"))
    )
    for r in sorted(config.business, key=lambda r: r.priority, reverse=True):
        if r.applies(act):
            return {
                **result,
                "selected": r.action == "include",
                "rule": r.id,
                "reason": r.reason,
            }
    return result
