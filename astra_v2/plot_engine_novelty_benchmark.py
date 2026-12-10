"""Read-only sequential comparison for plot-engine, mystery, and mixed supply.

Uses the same novelty and semantic gates as replenishment. It is an in-memory
diagnostic only: no proposal ledger, manifest, approval, or publisher writes.
"""
import json
from collections import Counter

from astra_v2.autonomous_story_proposals import proposal
from astra_v2.genre_story_supply import (
    balanced_genre_index, balanced_structure_index, genre_proposal,
)
from astra_v2.plot_engine_story_supply import plot_engine_proposal
from astra_v2.proposal_novelty_index import NoveltyIndex
from astra_v2.semantic_candidate_index import SemanticCandidateIndex


def _candidate(path, index, prior):
    if path == "plot_engine":
        return plot_engine_proposal(index * 4)
    if path == "mystery":
        return proposal(index * 2)
    if path == "mixed":
        if index % 4 == 0:
            return plot_engine_proposal(index)
        if index % 2:
            return genre_proposal(
                index,
                scenario_index=balanced_genre_index(index, prior),
                structure_index=balanced_structure_index(index, prior),
            )
        return proposal(index)
    raise ValueError("Unknown generator path")


def _run(path, sample_count):
    novelty = NoveltyIndex([])
    semantic = SemanticCandidateIndex([])
    prior = []
    accepted = []
    rejected = Counter()
    candidate_premise_ids, candidate_outcome_ids = set(), set()
    plot_engine_premise_ids, plot_engine_ids, plot_engine_outcome_ids = (
        set(), set(), set()
    )
    for index in range(sample_count):
        candidate = _candidate(path, index, prior)
        novelty_hit = novelty.is_near_duplicate(candidate)
        semantic_hit = semantic.match(candidate) is not None
        if novelty_hit or semantic_hit:
            reason = "both" if novelty_hit and semantic_hit else (
                "novelty_only" if novelty_hit else "semantic_only"
            )
            rejected[reason] += 1
            continue
        accepted.append(candidate)
        prior.append(candidate)
        novelty.add(candidate)
        semantic.add(candidate)
        premise_id = candidate.get("premise_id")
        outcome_id = candidate.get("outcome_id")
        engine_id = candidate.get("plot_engine_id")
        if premise_id:
            candidate_premise_ids.add(premise_id)
        if outcome_id:
            candidate_outcome_ids.add(outcome_id)
        if engine_id:
            plot_engine_ids.add(engine_id)
            if premise_id:
                plot_engine_premise_ids.add(premise_id)
            if outcome_id:
                plot_engine_outcome_ids.add(outcome_id)
    return {
        "attempted": sample_count,
        "accepted": len(accepted),
        "rejected": sample_count - len(accepted),
        "acceptance_rate": round(len(accepted) / sample_count, 4),
        "rejection_reasons": dict(sorted(rejected.items())),
        "unique_candidate_premises": len(candidate_premise_ids),
        "unique_candidate_outcomes": len(candidate_outcome_ids),
        "unique_plot_engine_premises": len(plot_engine_premise_ids),
        "unique_plot_engine_mechanisms": len(plot_engine_ids),
        "unique_plot_engine_outcomes": len(plot_engine_outcome_ids),
        "publication_approved": 0,
        "history_mutated": False,
    }


def compare(sample_count=240):
    if not isinstance(sample_count, int) or isinstance(sample_count, bool) or not 1 <= sample_count <= 1000:
        raise ValueError("sample_count must be an integer from 1 to 1000")
    return {
        "sample_count": sample_count,
        "gate": "NoveltyIndex + SemanticCandidateIndex threshold 0.72; unchanged",
        "paths": {name: _run(name, sample_count)
                  for name in ("plot_engine", "mystery", "mixed")},
        "interpretation": (
            "Synthetic sequential generator diagnostic only; not editorial quality, "
            "production inventory acceptance, or publication approval."
        ),
        "publication_approved": 0,
        "history_mutated": False,
    }


if __name__ == "__main__":
    print("ASTRA_PLOT_ENGINE_SEQUENTIAL_COMPARISON=" +
          json.dumps(compare(), sort_keys=True))
