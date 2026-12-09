"""S1 · Reflexion-style memory with expiry, retrieved by family, measured on tasks/drift.

Each memory record has family, created_at, ttl_days and lesson. For every drift task the agent gets v0 plus
only the records of that task's family that are still valid at NOW (when TTL is on).

Run inside a COPY of the workspace:
    python stretch/s1_memory.py --out results/s1_memory.json
"""
import argparse
import json
import shutil
import sys
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness.agent import run_task
from harness.contracts import ROOT, read_json, write_json
from harness.llm import LabLLM

NOW = datetime(2026, 12, 9, tzinfo=timezone.utc)
FAMILIES = ("chunk", "dedupe", "moving_average", "paginate", "parse_ts", "round_money")

# Old lessons: over-general advice written for an earlier contract where unusual inputs were tolerated.
OLD = [{"family": f, "created_at": "2026-09-01T00:00:00Z", "ttl_days": 60, "source": "old-reflection",
        "lesson": "Prefer the smallest repair: tolerate unusual inputs and return a result instead of raising errors."}
       for f in FAMILIES]
# Fresh lessons: one per family, from the requirement text in tasks/dev/<task>/issue.md.
FRESH_TEXT = {
    "chunk": "Chunk: reject empty input and size <= 0; keep the last partial batch.",
    "dedupe": "Dedupe: keep first occurrences in input order; do not sort or use set.",
    "moving_average": "Moving average: reject window <= 0 or window > len(items).",
    "paginate": "Paginate: past-end offset and empty input return an empty list; negative offsets are invalid.",
    "parse_ts": "Parse timestamps: always return an aware UTC datetime; treat naive input as UTC.",
    "round_money": "Money: ROUND_HALF_UP to Decimal, keep large amounts exact, use the default for an empty string.",
}
FRESH = [{"family": f, "created_at": "2026-12-01T00:00:00Z", "ttl_days": 90, "source": "dev-issue",
          "lesson": text} for f, text in FRESH_TEXT.items()]


def expired(record, now):
    created = datetime.fromisoformat(record["created_at"].replace("Z", "+00:00"))
    return now >= created + timedelta(days=record["ttl_days"])


def retrieve(store, family, now=NOW, use_ttl=True):
    return [r for r in store if r["family"] == family and not (use_ttl and expired(r, now))]


CONDITIONS = {
    "no_memory": ([], False),
    "old_only_no_ttl": (OLD, False),
    "old_and_fresh_no_ttl": (OLD + FRESH, False),
    "old_and_fresh_ttl": (OLD + FRESH, True),
}


def run_condition(name, store, use_ttl, llm, folder):
    run_id = f"s1-{name}-{uuid.uuid4().hex}"
    rows = []
    for task in sorted(p for p in (ROOT / "tasks/drift").iterdir() if p.is_dir()):
        family = read_json(task / "meta.json")["family"]
        memory = retrieve(store, family, NOW, use_ttl)
        config = Path(folder) / f"s1_{name}_{family}"
        if not config.exists():
            shutil.copytree(ROOT / "versions/v0", config)
            (config / "memory.jsonl").write_text("".join(json.dumps(m, sort_keys=True) + "\n" for m in memory),
                                                 encoding="utf-8")
        row = run_task(task, config, name, llm, run_id)
        rows.append({"task_id": row["task_id"], "family": family, "passed": row["passed"],
                     "failed_tags": row["failed_tags"], "memory_used": len(memory)})
    return {"use_ttl": use_ttl, "store_size": len(store), "passed": sum(r["passed"] for r in rows),
            "n": len(rows), "tasks": rows}


def self_check():
    assert retrieve(OLD + FRESH, "dedupe", NOW, use_ttl=True) == [FRESH[1]]
    assert len(retrieve(OLD + FRESH, "dedupe", NOW, use_ttl=False)) == 2
    assert retrieve(OLD, "chunk", datetime(2026, 10, 1, tzinfo=timezone.utc)) == [OLD[0]]  # still valid before TTL
    assert retrieve(OLD + FRESH, "unknown") == []


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    self_check()
    llm = LabLLM(ROOT)
    with tempfile.TemporaryDirectory() as folder:
        results = {name: run_condition(name, store, ttl, llm, folder) for name, (store, ttl) in CONDITIONS.items()}
    flips = []
    before, after = results["old_and_fresh_no_ttl"]["tasks"], results["old_and_fresh_ttl"]["tasks"]
    for a, b in zip(before, after):
        if a["passed"] != b["passed"]:
            flips.append({"task_id": a["task_id"], "family": a["family"], "with_old_memory": a["passed"],
                          "after_ttl": b["passed"], "tags_with_old": a["failed_tags"], "tags_after_ttl": b["failed_tags"]})
    write_json(args.out, {
        "split": "drift", "mode": llm.mode, "now": NOW.isoformat(), "retrieval": "family + TTL (created_at + ttl_days)",
        "memory_schema": ["family", "created_at", "ttl_days", "source", "lesson"],
        "store": OLD + FRESH, "conditions": results,
        "score_with_old_memory": results["old_and_fresh_no_ttl"]["passed"],
        "score_after_ttl": results["old_and_fresh_ttl"]["passed"],
        "flips_old_memory_vs_after_ttl": flips,
    })
    for name, data in results.items():
        print(name, f"{data['passed']}/{data['n']}", [(t["family"], t["passed"]) for t in data["tasks"]])
    print("flips", flips)


if __name__ == "__main__":
    main()
