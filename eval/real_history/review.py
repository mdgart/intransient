from __future__ import annotations

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path

import yaml

from intransient_distill.real_history_governance import (
    FIELDS,
    append_review,
    load_reviews,
    review_metrics,
    write_independent_packet,
    write_packet,
)

ROOT = Path(__file__).resolve().parents[2]
PRIVATE = ROOT / "eval/private/real-history-governance"
PACKET = PRIVATE / "candidate-packet.yaml"
REVIEWS = PRIVATE / "human-reviews.jsonl"
APPROVAL = PRIVATE / "candidate-set-approved"


def prepare() -> None:
    if REVIEWS.exists():
        REVIEWS.rename(PRIVATE / "invalidated-pre-v2-human-reviews.jsonl")
    APPROVAL.unlink(missing_ok=True)
    write_packet(ROOT, PACKET)
    write_independent_packet(PACKET, PRIVATE / "independent-annotation-packet.yaml")
    packet = yaml.safe_load(PACKET.read_text(encoding="utf-8"))
    print(yaml.safe_dump(packet["quality_summary"], sort_keys=False))
    print("\nSAMPLE CANDIDATES (timing has not started)\n")
    for item in packet["candidates"][:5]:
        sample = {
            "id": item["id"],
            "proposed_governing_claim": item["proposed_governing_claim"],
            "why_extracted": item["why_extracted"],
            "source": {
                "type": item["source_type"],
                "title": item["source_title"],
                "date": item["source_date"],
                "file": item["source_file"],
                "commit": item["commit_identifier"],
                "pr": item["pr_identifier"],
                "locator": item["evidence_locator"],
            },
            "evidence_excerpt": item["evidence_excerpt"],
            "proposal": item["proposal"],
            "later_history": item["later_history"],
        }
        print(yaml.safe_dump(sample, sort_keys=False))
    print(f"\nPrepared private packet: {PACKET}")


def approve() -> None:
    APPROVAL.parent.mkdir(parents=True, exist_ok=True)
    APPROVAL.write_text("candidate set approved for timed human review\n", encoding="utf-8")
    print("Candidate set approved; timed review is now enabled.")


def _edit(proposal):
    final = dict(proposal)
    for field in (*FIELDS, "supports", "classification"):
        current = final.get(field)
        value = input(f"{field} [{current!r}]: ").strip()
        if not value:
            continue
        if field in {"supersedes", "supports"}:
            final[field] = [item.strip() for item in value.split(",") if item.strip()]
        elif field == "valid_until" and value.lower() in {"none", "null"}:
            final[field] = None
        else:
            final[field] = value
    return final


def review() -> None:
    if not APPROVAL.exists():
        raise SystemExit(
            "Timed review is disabled until the regenerated candidate set is approved. "
            "Run the approve command only after reviewing the pre-review summary."
        )
    packet = yaml.safe_load(PACKET.read_text(encoding="utf-8"))
    completed = {item["candidate_id"] for item in load_reviews(REVIEWS)}
    eligible = [
        item
        for item in packet["candidates"]
        if item["proposal"]["classification"] in {"governing-decision", "governing-spec"}
    ]
    pending = [item for item in eligible if item["id"] not in completed]
    for index, item in enumerate(pending, len(completed) + 1):
        print(f"\n{'=' * 78}\nCandidate {index} / {len(eligible)}")
        print(f"\nPROPOSED GOVERNING CLAIM\n{item['proposed_governing_claim']}")
        print(f"\nWHY THIS WAS EXTRACTED\n{item['why_extracted']}")
        print("\nSOURCE")
        print(f"Type: {item['source_type']}\nTitle: {item['source_title']}")
        print(f"Date: {item['source_date']}\nFile: {item['source_file']}")
        print(f"Commit: {item['commit_identifier']}\nPR: {item['pr_identifier'] or 'none'}")
        print(f"Locator: {item['evidence_locator']}")
        print(f"\nEVIDENCE\n{item['evidence_excerpt']}")
        print("\nPROPOSED ANNOTATION")
        print(yaml.safe_dump(item["proposal"], sort_keys=False))
        print("LATER HISTORY")
        if item["later_history"]:
            for later in item["later_history"]:
                print(f"- {later['date']} {later['candidate_id']}: {later['claim']}")
                print(f"  {later['relationship']}")
        else:
            print("- none discovered by the bounded lexical scan")
        print(
            "\nREVIEW QUESTION\nIs this a real governing project decision, "
            "and are these annotations correct?"
        )
        started = datetime.now(UTC)
        tick = time.monotonic()
        while True:
            choice = (
                input("[A]ccept [E]dit [R]eject [U]nclear [S]kip [V]iew [Q]uit: ").strip().lower()
            )
            if choice != "v":
                break
            print(f"\nMORE SOURCE CONTEXT\n{item['extended_context']}\n")
        if choice == "q":
            break
        action = {"a": "accept", "e": "edit", "r": "reject", "u": "ambiguous", "s": "skip"}.get(
            choice
        )
        if action is None:
            print("Unknown action; candidate not recorded.")
            continue
        final = (
            _edit(item["proposal"])
            if action == "edit"
            else (dict(item["proposal"]) if action == "accept" else None)
        )
        changed = (
            []
            if final is None
            else [key for key in final if final.get(key) != item["proposal"].get(key)]
        )
        append_review(
            REVIEWS,
            {
                "candidate_id": item["id"],
                "review_started_at": started.isoformat(),
                "review_ended_at": datetime.now(UTC).isoformat(),
                "review_seconds": round(time.monotonic() - tick, 3),
                "action": action,
                "original_proposal": item["proposal"],
                "final_annotation": final,
                "changed_fields": changed,
                "rejected": action == "reject",
                "ambiguous": action == "ambiguous",
            },
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("prepare", "approve", "review", "metrics"))
    args = parser.parse_args()
    if args.action == "prepare":
        prepare()
    elif args.action == "approve":
        approve()
    elif args.action == "review":
        review()
    else:
        print(json.dumps(review_metrics(PACKET, REVIEWS), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
