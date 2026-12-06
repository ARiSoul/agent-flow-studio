"""The ``yaml flow`` block of a Claude Code skill: the flow's only copy, read and written in place."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from ..claude_sessions import _NoAliases
from ..messages import MsgError, msg
from . import doc as _doc

_FILE = re.compile(r"^[\w.-]{1,80}$")
_OPEN = re.compile(r"^```yaml flow[ \t]*\r?$")
_CLOSE = re.compile(r"^```[ \t]*\r?$")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class CCInput(_Strict):
    type: Literal["text", "number", "choice", "bool", "path"] = "text"
    optional: bool = False
    default: Any = None
    options: list[str] = []
    description: str = ""
    key: bool = False


class CCStep(_Strict):
    agent: str | None = None
    gate: Literal["human", "stop"] | None = None
    reads: list[str] = []
    writes: list[str] = []
    shows: list[str] = []
    note: str = ""
    message: str = ""
    max_runs: int = Field(3, ge=1, le=20)
    join: Literal["all", "any"] = "all"

    @model_validator(mode="after")
    def _one_kind(self) -> CCStep:
        if (self.agent is None) == (self.gate is None):
            raise MsgError(msg("cc.step_kind",
                               "a step is an agent step (agent) or a gate (gate), not both or neither"))
        return self

    @field_validator("reads", "writes", "shows")
    @classmethod
    def _names(cls, names: list[str]) -> list[str]:
        for n in names:
            if not _FILE.match(n):
                raise MsgError(msg("cc.file_name",
                                   "{name} is not a file name in the work folder (no folders)",
                                   name=repr(n)))
        return names


class CCEdge(_Strict):
    from_: str = Field(alias="from")
    to: str
    on: Literal["approve", "reply"] | None = None
    when: str = ""
    label: str = Field("", max_length=40)


class CCFlow(_Strict):
    version: Literal[1] = 1
    title: str
    inputs: dict[str, CCInput] = {}
    steps: dict[str, CCStep]
    edges: list[CCEdge] = []


@dataclass
class Skill:
    doc: _doc.Doc
    block_span: tuple[int, int] | None  # the block's inner YAML, as offsets in doc.body
    flow_raw: Any
    flow: CCFlow | None
    error: str | None


class _Loader(_NoAliases):
    """YAML where only true/false are booleans: ``on`` is a plain word (an edge's key)."""


class _Dumper(yaml.SafeDumper):
    pass


_BOOL = re.compile(r"^(?:true|false)$")
for _cls in (_Loader, _Dumper):
    _cls.yaml_implicit_resolvers = {
        k: [(t, r) for t, r in v if t != "tag:yaml.org,2002:bool"]
        for k, v in yaml.SafeLoader.yaml_implicit_resolvers.items()
    }
    _cls.add_implicit_resolver("tag:yaml.org,2002:bool", _BOOL, list("tf"))


def _spans(body: str) -> list[tuple[int, int]]:
    """Inner-YAML spans of every ``yaml flow`` block."""
    out: list[tuple[int, int]] = []
    pos = 0
    start: int | None = None
    for line in re.findall(r"[^\n]*\n|[^\n]+", body):
        if start is None:
            if _OPEN.match(line.rstrip("\n")):
                start = pos + len(line)
        elif _CLOSE.match(line.rstrip("\n")):
            out.append((start, pos))
            start = None
        pos += len(line)
    if start is not None:  # an unclosed block runs to the end
        out.append((start, pos))
    return out


def _problem(e: ValidationError) -> str:
    for err in e.errors():
        ctx = err.get("ctx", {}).get("error")
        if isinstance(ctx, MsgError):
            return str(ctx.msgs[0])
    err = e.errors()[0]
    where = ".".join(str(p) for p in err["loc"])
    return msg("cc.block_invalid", "the flow block is not valid: {where}: {reason}",
               where=where or "block", reason=err["msg"])


def read_skill(text: str) -> Skill:
    d = _doc.parse(text)
    spans = _spans(d.body)
    if not spans:
        return Skill(d, None, None, None,
                     msg("cc.no_block", "the skill has no ```yaml flow block"))
    if len(spans) > 1:
        return Skill(d, None, None, None,
                     msg("cc.two_blocks", "the skill has {n} ```yaml flow blocks; there must be one",
                         n=len(spans)))
    span = spans[0]
    try:
        raw = yaml.load(d.body[span[0]:span[1]], Loader=_Loader)
    except yaml.YAMLError as e:
        return Skill(d, span, None, None,
                     msg("cc.block_yaml", "the flow block is not valid YAML: {reason}",
                         reason=str(e).replace("\n", " ")))
    try:
        flow = CCFlow.model_validate(raw)
    except ValidationError as e:
        return Skill(d, span, raw, None, _problem(e))
    return Skill(d, span, raw, flow, None)


def dump_flow(flow: CCFlow) -> str:
    data = {"version": 1, **flow.model_dump(by_alias=True, exclude_defaults=True)}
    return yaml.dump(data, Dumper=_Dumper, sort_keys=False, allow_unicode=True,
                     default_flow_style=False, width=10_000)


def write_skill(sk: Skill, flow: CCFlow, name: str, description: str) -> str:
    d = sk.doc
    if _doc.get(d, "name") != name:
        d = _doc.put(d, "name", name)
    if _doc.get(d, "description") != description:
        d = _doc.put(d, "description", description)
    inner = dump_flow(flow).replace("\n", d.eol)
    body = d.body
    if sk.block_span is not None:
        body = body[:sk.block_span[0]] + inner + body[sk.block_span[1]:]
    else:
        e = d.eol
        body = body + e + "```yaml flow" + e + inner + "```" + e
    return _doc.render(_doc.Doc(d.bom, d.eol, d.front, body, d.head, d.tail))
