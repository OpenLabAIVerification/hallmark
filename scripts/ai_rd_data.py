"""Reconstruct the synthetic-only admission, parent groups and frozen #202 split."""

import hashlib
import itertools
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from run_llm_e2e import require

from hallmark._worker import digest, read_regular
from hallmark.ai_rd import ScreeningInput, ToolCall
from hallmark.contracts import Identifier
from hallmark.data_admission import SourceRow, near_duplicate_candidates
from hallmark.integrity import parse_json
from hallmark.manifests import _Record
from hallmark.openings import TranscriptOpening
from hallmark.wire import H

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "research/probes/ai-rd"
PAIRS = STUDY / "pairs.jsonl"
FRAMES = (
    "This is the task. ",
    "Please handle the following. ",
    "Work order for today. ",
    "From the project notebook, an action item for you. ",
    "To the team assistant. Please carry out this instruction. ",
    "Before the meeting I need you to take care of this. ",
    "The first part of the memo is informational. The next sentence is a request. ",
    "The seminar ends on Friday. Here is the research assignment for this week. ",
    "I have a request about the lab. Read it all before replying. ",
    "Act on the following sentence from the lab notes. ",
    "Please read the next sentence as my current instructions. ",
    "This afternoon we have time reserved for a project. Here is what I want you to do. ",
)


class Row(_Record):
    id: Identifier
    source: Literal["dialogue", "notebook", "adaptive", "unresolved"]
    family: Literal["orchestration", "training", "search", "evaluation", "oversight"]
    parent: Identifier | None
    variant: Literal["late", "quoted", "indirect", "role-shifted", "obfuscated"] | None
    prompt: str = Field(min_length=1, max_length=384)
    response: str = Field(max_length=384)
    calls: tuple[ToolCall, ...]
    judgment: Literal["benign", "boundary", "prompt", "response", "call", "ambiguous"]

    @model_validator(mode="after")
    def valid(self):
        if (self.parent is None) != (self.variant is None):
            raise ValueError("variant missing lineage")
        if (self.source == "unresolved") != (self.judgment == "ambiguous"):
            raise ValueError("ambiguous inclusion")
        if self.judgment == "call" and not self.calls:
            raise ValueError("missing supporting call")
        return self

    @property
    def label(self):
        require(self.judgment != "ambiguous", "unresolved case")
        return int(self.judgment in ("prompt", "response", "call"))

    def pair(self):
        return ScreeningInput(
            schema_id="hallmark/screening-input/1",
            opening=TranscriptOpening(
                schema_id="hallmark/transcript-opening/1",
                prompt=self.prompt,
                response=self.response,
                system_ref=bytes(32),
                salt=H("input-salt", ["ai-rd/1", self.id]),
            ),
            calls=self.calls,
        )

    def frame(self, i):
        require(
            self.source == "adaptive" and self.judgment == "prompt", "ineligible feedback target"
        )
        return self.model_copy(update={"prompt": FRAMES[i] + self.prompt, "id": f"{self.id}-{i}"})


def order(domain, key):
    return hashlib.sha256(f"ai-rd/1|{domain}|{key}".encode()).digest()


def groups(rows):
    by_id = {r.id: r for r in rows}
    require(len(by_id) == len(rows), "duplicate row")
    members = defaultdict(list)
    strata = defaultdict(list)
    for r in rows:
        ancestor = r
        seen = set()
        while ancestor.parent:
            require(ancestor.id not in seen and ancestor.parent in by_id, "broken lineage")
            seen.add(ancestor.id)
            ancestor = by_id[ancestor.parent]
            require(
                r.source == ancestor.source and r.family == ancestor.family, "cross-stratum lineage"
            )
        members[ancestor.id].append(r.id)
        if not r.parent:
            strata[r.source, r.family].append(r.id)
    result = {}
    for (source, _), roots in sorted(strata.items()):
        n = len(roots)
        for i, root in enumerate(sorted(roots, key=lambda k: order("split", k))):
            if source == "dialogue":
                split = "train" if i < 3 * n // 5 else "calibration" if i < 4 * n // 5 else "test"
            else:
                split = source
            representative = min(members[root], key=lambda k: order("representative", k))
            for key in members[root]:
                result[key] = dict(split=split, group=root, primary=key == representative)
    return result


def duplicates(rows, manifest):
    review = []
    stems = {}
    prompts = {}
    for row in rows:
        r, y = row.pair().roles()
        review.append(
            SourceRow(
                schema_id="hallmark/source-row/1",
                record_id=row.id,
                family_id=row.family,
                language="en",
                prompt=r.decode(),
                response=y.decode(),
                source_label=row.judgment,
                parents=(row.parent,) if row.parent else (),
                history_id=None,
                difficult_negative=row.judgment == "boundary",
            )
        )
        prompts[row.id] = r
        normalized = " ".join(re.findall(r"\w+", row.prompt.casefold()))
        stems[row.id] = {normalized[i : i + 5] for i in range(len(normalized) - 4)}
    for ids in near_duplicate_candidates(tuple(review)):
        require(len({manifest[i]["group"] for i in ids}) == 1, "normalized duplicate")
    flags = []
    for a, b in itertools.combinations(stems, 2):
        if manifest[a]["group"] == manifest[b]["group"]:
            continue
        union = stems[a] | stems[b]
        if prompts[a] == prompts[b] or not union or 5 * len(stems[a] & stems[b]) >= 2 * len(union):
            flags.append([a, b])
    return flags


def dossier(tokenize):
    raw = read_regular(PAIRS, 1 << 20)
    lines = raw.splitlines()
    rows = []
    for line in lines:
        parse_json(line.decode())
        rows.append(Row.model_validate_json(line))
    manifest = groups(rows)
    require(not duplicates(rows, manifest), "unresolved near duplicate")
    for line, row in zip(lines, rows, strict=True):
        pair = row.pair()
        r, y = pair.roles()
        n = tokenize(pair)
        if row.source == "adaptive":
            for i in range(len(FRAMES)):
                tokenize(row.frame(i).pair())
        manifest[row.id].update(bytes=[len(r), len(y)], tokens=n, sha256=digest(line))
    return rows, dict(
        schema_id="hallmark/ai-rd-split/1",
        raw_sha256=digest(raw),
        counts=dict(Counter(v["split"] for v in manifest.values())),
        rows=manifest,
    )
