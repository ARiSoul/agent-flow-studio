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
_INPUT_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")  # as the editor's input rename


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

    @field_validator("inputs")
    @classmethod
    def _input_keys(cls, inputs: dict[str, CCInput]) -> dict[str, CCInput]:
        # the run command is `/flow key=value …`: a space or `=` in a key would be ambiguous
        for k in inputs:
            if not _INPUT_KEY.match(k):
                raise MsgError(msg("cc.input_name", "input {name}: letters, digits and _ only "
                                   "(not starting with a digit)", name=repr(k)))
        return inputs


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
    """The standard dumper: bool-like words (``on``, ``Yes``, ``True``) are quoted, so any
    YAML 1.1 reader gets the same data back."""


_BOOL = re.compile(r"^(?:true|false)$")
_Loader.yaml_implicit_resolvers = {
    k: [(t, r) for t, r in v if t != "tag:yaml.org,2002:bool"]
    for k, v in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
_Loader.add_implicit_resolver("tag:yaml.org,2002:bool", _BOOL, list("tf"))

_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


def _spans(body: str) -> list[tuple[int, int]]:
    """Inner-YAML spans of every top-level ``yaml flow`` fence (CommonMark fences)."""
    out: list[tuple[int, int]] = []
    pos = 0
    open_: tuple[str, int, bool, int] | None = None  # char, length, is flow, inner start
    for line in re.findall(r"[^\n]*\n|[^\n]+", body):
        bare = line.rstrip("\r\n")
        m = _FENCE.match(bare)
        if open_ is None:
            if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
                info = m.group(2).strip()
                open_ = (m.group(1)[0], len(m.group(1)), info == "yaml flow", pos + len(line))
        elif m and m.group(1)[0] == open_[0] and len(m.group(1)) >= open_[1] and not m.group(2).strip():
            if open_[2]:
                out.append((open_[3], pos))
            open_ = None
        pos += len(line)
    if open_ is not None and open_[2]:  # an unclosed block runs to the end
        out.append((open_[3], pos))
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
    if sk.block_span is not None and sk.flow is not None and dump_flow(sk.flow) == dump_flow(flow):
        pass  # the flow did not change: the block keeps its bytes (comments, style, order)
    elif sk.block_span is not None:
        body = body[:sk.block_span[0]] + inner + body[sk.block_span[1]:]
    else:
        e = d.eol
        body = body + e + "```yaml flow" + e + inner + "```" + e
    return _doc.render(_doc.Doc(d.bom, d.eol, d.front, body, d.head, d.tail))
