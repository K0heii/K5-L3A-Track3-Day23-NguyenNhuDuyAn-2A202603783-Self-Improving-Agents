"""S4 · Claude Code as proposer. Same input as the core proposer, same guard/lock/gate afterwards.

Run inside a fresh COPY of the workspace whose core candidate, lock and val traces were removed:
    python stretch/s4_claude_code.py prepare --out s4_prompt.txt     # dev-only messages for `claude -p`
    claude -p --tools "" < s4_prompt.txt > s4_response.txt           # from an empty folder, no tools
    python stretch/s4_claude_code.py apply --response s4_response.txt
    python run.py lock && python run.py val --version v1 && python run.py gate
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness.contracts import ROOT, read_json
from starter.propose import build_reflection_prompt, make_candidate, parse_proposal


def prepare(out):
    messages = build_reflection_prompt(read_json(ROOT / "results/failure_clusters.json"), ROOT / "versions/v0")
    text = "\n\n".join(f"[{m['role']}]\n{m['content']}" for m in messages)
    text += "\n\nReply with only the JSON object, no prose and no code fence."
    Path(out).write_text(text, encoding="utf-8")


def apply(response):
    raw = Path(response).read_text(encoding="utf-8")
    fenced = re.fullmatch(r"\s*```(?:json)?[ \t]*\r?\n(.*?)\r?\n```\s*", raw, re.DOTALL)
    proposal = parse_proposal(fenced[1] if fenced else raw.strip())
    make_candidate(proposal, ROOT / "versions/v0", ROOT / "candidates/v1")
    print(json.dumps({"change_type": proposal.change_type, "target_file": proposal.target_file}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("prepare").add_argument("--out", required=True)
    sub.add_parser("apply").add_argument("--response", required=True)
    args = parser.parse_args()
    prepare(args.out) if args.cmd == "prepare" else apply(args.response)
