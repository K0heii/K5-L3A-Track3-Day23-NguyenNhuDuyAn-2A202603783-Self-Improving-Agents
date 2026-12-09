"""S2 · Winner's curse: build K=5 candidates from dev clusters only, pick the best on val, recheck on val_b.

Run inside a COPY of the workspace (it writes candidates/s2_*, results/candidate.json and the ledger there):
    python stretch/s2_search.py --out results/s2_search.json
"""
import argparse
import shutil
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness.agent import run_task
from harness.contracts import ROOT, read_json, write_json
from harness.llm import LabLLM
from starter.guard import check_candidate
from starter.propose import Proposal, make_candidate
from tools.lock import val_index
from tools.winners_curse import simulate

# One line per dev cluster, each taken from the dev issue.md wording (see submission/REPORT.md).
CHUNK = "Chunk: reject empty input and size <= 0; keep the last partial batch."
DEDUPE = "Dedupe: keep first occurrences in input order; do not sort or use set."
WINDOW = "Moving average: reject window <= 0 or window > len(items)."

# Fixed before any S2 measurement: a mechanical enumeration of the three dev clusters and two change types.
CANDIDATES = {
    "s2_all_prompt": ("edit_prompt", "system_prompt.md", [CHUNK, DEDUPE, WINDOW], "chunk:edge_empty"),
    "s2_chunk": ("edit_prompt", "system_prompt.md", [CHUNK], "chunk:edge_empty"),
    "s2_dedupe": ("edit_prompt", "system_prompt.md", [DEDUPE], "dedupe:edge_order"),
    "s2_window": ("edit_prompt", "system_prompt.md", [WINDOW], "moving_average:edge_window"),
    "s2_all_skill": ("add_skill", "skills/edge_cases.md", [CHUNK, DEDUPE, WINDOW], "chunk:edge_empty"),
}
RULE = "Chọn ứng viên có số bài đạt val cao nhất; hòa thì chọn token/tác vụ thấp hơn, rồi theo tên."
NOTE = ("5 ứng viên được liệt kê máy móc từ 3 cụm dev (từng cụm và cả 3, hai kiểu thay đổi), "
        "nhưng thiết kế sau khi đã thấy kết quả val của core v1, nên val ở đây càng không độc lập; "
        "val_b là tập duy nhất chưa được nhìn.")


def build(name, kind, target, lines, cluster):
    base = ROOT / "versions/v0"
    prompt = (base / "system_prompt.md").read_text(encoding="utf-8")
    content = prompt.rstrip("\n") + "\n" + " ".join(lines) + "\n" if kind == "edit_prompt" else "\n".join(lines) + "\n"
    out = ROOT / "candidates" / name
    if out.exists():
        shutil.rmtree(out)
    make_candidate(Proposal(kind, target, content, cluster, "S2 enumeration of dev clusters", 0, 0), base, out)
    guard = check_candidate(base, out, read_json(ROOT / "MUTABLE.json"), val_index())
    return out, guard


def measure(config, split, llm):
    run_id = f"s2-{split}-{uuid.uuid4().hex}"
    rows = [run_task(path, config, config.name, llm, run_id)
            for path in sorted((ROOT / "tasks" / split).iterdir()) if path.is_dir()]
    tokens = sum(r["usage"]["prompt_tokens"] + r["usage"]["completion_tokens"] for r in rows)
    return {"passed": sum(r["passed"] for r in rows), "n": len(rows), "tokens_per_task": tokens / len(rows),
            "critical": sum(r["critical"] for r in rows),
            "results": {r["task_id"]: r["passed"] for r in rows}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if (ROOT / ".git").exists() and (ROOT / "results/lock.json").exists() and ROOT.name != "t3d23-stretch":
        sys.exit("Chạy trong bản sao workspace stretch để không ghi vào ledger core")
    llm = LabLLM(ROOT)
    v0 = ROOT / "versions/v0"
    report = {"k": len(CANDIDATES), "mode": llm.mode, "selection_rule": RULE, "note": NOTE,
              "baseline_v0": {"val": measure(v0, "val", llm)}, "candidates": []}
    for name, spec in CANDIDATES.items():
        path, guard = build(name, *spec)
        entry = {"name": name, "change_type": spec[0], "target_file": spec[1], "lesson": " ".join(spec[2]),
                 "guard_ok": guard.ok, "guard_codes": guard.reason_codes}
        if guard.ok:
            entry["val"] = measure(path, "val", llm)
        report["candidates"].append(entry)
    scored = [c for c in report["candidates"] if "val" in c]
    best = min(scored, key=lambda c: (-c["val"]["passed"], c["val"]["tokens_per_task"], c["name"]))
    report["selected"] = best["name"]
    report["selected_val_rate"] = best["val"]["passed"] / best["val"]["n"]
    report["selected_val_b"] = measure(ROOT / "candidates" / best["name"], "val_b", llm)
    report["baseline_v0"]["val_b"] = measure(v0, "val_b", llm)
    report["selected_val_b_rate"] = report["selected_val_b"]["passed"] / report["selected_val_b"]["n"]
    report["optimism_pp"] = 100 * (report["selected_val_rate"] - report["selected_val_b_rate"])
    report["simulation"] = {**simulate(), "candidates": 5, "tasks": 40,
                            "command": "python tools/winners_curse.py"}
    write_json(args.out, report)
    for c in scored:
        print(c["name"], f"val {c['val']['passed']}/{c['val']['n']}", f"{c['val']['tokens_per_task']:.1f} tok")
    print("selected", best["name"], "val_b", report["selected_val_b"]["passed"], "/", report["selected_val_b"]["n"],
          "| v0 val_b", report["baseline_v0"]["val_b"]["passed"])


if __name__ == "__main__":
    main()
