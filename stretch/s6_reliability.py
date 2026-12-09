"""S6 · Reliability: run val three times for v0 and the locked v1, compute pass@3 / pass^3, plus drift alerts.

Run inside a COPY of the workspace:
    python stretch/s6_reliability.py --out results/s6_reliability.json
"""
import argparse
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness.agent import run_task
from harness.contracts import ROOT, utc_now, write_json
from harness.llm import LabLLM
from tools.drift_series import alerts, reliability

RUNS = 3


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    llm = LabLLM(ROOT)
    tasks = sorted(path for path in (ROOT / "tasks/val").iterdir() if path.is_dir())
    report = {"split": "val", "runs": RUNS, "mode": llm.mode, "configs": {}}
    for name, config in (("v0", ROOT / "versions/v0"), ("v1", ROOT / "candidates/v1")):
        runs, matrix = [], {}
        for i in range(RUNS):
            run_id = f"s6-{name}-{i}-{uuid.uuid4().hex}"
            rows = [run_task(path, config, name, llm, run_id) for path in tasks]
            runs.append({"run": i + 1, "run_id": run_id, "started_note": utc_now(), "mode": llm.mode,
                         "model": rows[0]["model"], "seed": rows[0]["seed"],
                         "passed": sum(r["passed"] for r in rows), "n": len(rows)})
            for r in rows:
                matrix.setdefault(r["task_id"], []).append(r["passed"])
        unstable = sorted(t for t, v in matrix.items() if any(v) and not all(v))
        report["configs"][name] = {"conditions": runs, **reliability(list(matrix.values())),
                                   "unstable_tasks": unstable}
    report["drift_alerts"] = alerts()
    report["alert_weeks"] = [row["week"] for row in report["drift_alerts"] if row["alert"]]
    report["note"] = ("Mode mock tất định và có cache .cache/llm, nên ba lượt cho cùng kết quả và pass@3 = pass^3. "
                      "Muốn thấy chênh lệch phải chạy live, mỗi lượt một workspace mới.")
    write_json(args.out, report)
    for name, data in report["configs"].items():
        print(name, [c["passed"] for c in data["conditions"]], "pass@3", data["pass_at_k"], "pass^3", data["pass_all_k"])
    print("alert weeks", report["alert_weeks"])


if __name__ == "__main__":
    main()
