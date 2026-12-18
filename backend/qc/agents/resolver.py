# -*- coding: utf-8 -*-
"""Proposal 的确定性冲突合并器。"""

from __future__ import annotations

from collections import defaultdict
from typing import Iterable

from ..srt_writer import SubtitleCorrection
from .models import Proposal, Resolution, ValidationDecision


class ConflictResolver:
    """所有 Agent 提案进入最终结果前的唯一合并入口。"""

    PRIORITY = {
        "basic": 1,
        "splitter": 2,
        "semantic": 3,
        "validator": 4,
    }

    def resolve(self, proposals: Iterable[Proposal]) -> Resolution:
        grouped: dict[int, list[Proposal]] = defaultdict(list)
        for proposal in proposals:
            grouped[proposal.source_index].append(proposal)

        corrections: dict[int, SubtitleCorrection] = {}
        sources: dict[int, str] = {}
        conflicts = 0
        review_flags: list[int] = []

        for source_index, candidates in grouped.items():
            ordered = sorted(
                candidates,
                key=lambda item: (
                    self.PRIORITY.get(item.agent, 0),
                    item.confidence,
                    item.version,
                    item.agent,
                ),
                reverse=True,
            )
            winner = ordered[0]
            corrections[source_index] = winner.to_correction()
            sources[source_index] = winner.agent
            if len({(item.agent, item.corrected_segments) for item in candidates}) > 1:
                conflicts += len(candidates) - 1
                if len({item.corrected_segments for item in candidates}) > 1 and all(
                    item.confidence == winner.confidence
                    and self.PRIORITY.get(item.agent, 0) == self.PRIORITY.get(winner.agent, 0)
                    for item in candidates
                ):
                    review_flags.append(source_index)

        return Resolution(
            corrections=corrections,
            sources=sources,
            conflicts_resolved=conflicts,
            review_flags=tuple(sorted(set(review_flags))),
        )

    def apply_validation(
        self,
        resolution: Resolution,
        decisions: Iterable[ValidationDecision],
    ) -> Resolution:
        corrections = dict(resolution.corrections)
        sources = dict(resolution.sources)
        review_flags = set(resolution.review_flags)

        for decision in decisions:
            if decision.source_index not in corrections:
                continue
            if decision.status == "rejected":
                corrections.pop(decision.source_index, None)
                sources.pop(decision.source_index, None)
            elif decision.status == "modified":
                current = corrections[decision.source_index]
                corrections[decision.source_index] = SubtitleCorrection.create(
                    subtitle_index=current.subtitle_index,
                    issue_types=current.issue_types,
                    original_text=current.original_text,
                    corrected_segments=list(decision.segments),
                    reason=decision.reason or current.reason,
                )
                sources[decision.source_index] = "validator"
            elif decision.status != "passed":
                review_flags.add(decision.source_index)

        return Resolution(
            corrections=corrections,
            sources=sources,
            conflicts_resolved=resolution.conflicts_resolved,
            review_flags=tuple(sorted(review_flags)),
        )
