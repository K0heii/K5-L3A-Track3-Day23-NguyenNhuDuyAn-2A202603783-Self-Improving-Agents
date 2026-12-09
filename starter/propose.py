import json
import shutil
from pathlib import Path

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.proposals import Proposal, parse_proposal, write_candidate_record


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content.

    Message cuối có content là chuỗi JSON với 3 khóa split ("dev"), cards và
    config. Card lấy từ các cụm đầu danh sách theo đúng thứ tự nhận vào, tối
    đa min(3, max_cards) và không âm. Mỗi card có key, count (len task_ids) và
    events tóm tắt từ dev (chỉ giữ suite, passed, attempt, failed_tags).
    config ánh xạ đường dẫn tương đối (system_prompt.md, skills/*.md,
    memory.jsonl) sang nội dung của snapshot. Không gửi nội dung test hoặc
    metadata riêng của evaluator. Từ chối cụm ngoài dev
    bằng ValueError. Ví dụ 5 cụm dev với max_cards=9 cho tối đa 3 card.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    if any(not isinstance(cluster, dict) or cluster.get("split") != "dev" for cluster in clusters):
        raise ValueError("Proposer chỉ nhận cụm dev")
    keep = ("suite", "passed", "attempt", "failed_tags")
    cards = [{
        "key": cluster["key"],
        "count": len(cluster.get("task_ids", [])),
        "events": [{k: item["event"][k] for k in keep if k in item.get("event", {})}
                   for item in cluster.get("evidence", [])],
    } for cluster in clusters[:max(0, min(3, max_cards))]]
    config_dir = Path(config_dir)
    config = {"system_prompt.md": (config_dir / "system_prompt.md").read_text(encoding="utf-8")}
    for skill in sorted((config_dir / "skills").glob("*.md")):
        config[f"skills/{skill.name}"] = skill.read_text(encoding="utf-8")
    memory = config_dir / "memory.jsonl"
    config["memory.jsonl"] = memory.read_text(encoding="utf-8") if memory.exists() else ""
    system = (
        "You improve a bugfix agent's configuration from its own dev failures. "
        "Propose exactly one change: edit_prompt (system_prompt.md), add_skill (skills/<name>.md) "
        "or add_memory (memory.jsonl). Ground it in the failure cards only. Reply with one JSON object "
        "with keys change_type, target_file, content, target_cluster, hypothesis, "
        "predicted_delta_pp, predicted_token_change_pct."
    )
    payload = {"split": "dev", "cards": cards, "config": config}
    return [{"role": "system", "content": system},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False, sort_keys=True)}]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir.

    Tạo đúng 1 thay đổi cấu hình, rồi gọi write_candidate_record(out_dir,
    proposal, before, after) với nội dung trước và sau của target_file để ghi
    diff cạnh out_dir và results/candidate.json. edit_prompt và add_skill thay
    hoặc tạo cả tệp, add_memory nối vào cuối memory.jsonl. Không sửa
    state.json: checksum memory do bước release tính lại, sửa ở đây sẽ thành
    tệp đổi thứ hai và bị guard từ chối. Giữ nguyên các tệp khác. Từ chối ghi đè thư mục
    ứng viên, skill trùng và thay đổi rỗng bằng ValueError. Lỗi đọc hoặc ghi
    có thể gây OSError. Ví dụ nối 3 dòng memory chỉ đổi 1 tệp và sinh 1 diff.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    base_dir, out_dir = Path(base_dir), Path(out_dir)
    if out_dir.exists():
        raise ValueError("Thư mục ứng viên đã tồn tại")
    target = proposal.target_file
    before_path = base_dir / target
    before = before_path.read_text(encoding="utf-8") if before_path.exists() else ""
    if proposal.change_type == "edit_prompt":
        after = proposal.content
    elif proposal.change_type == "add_skill":
        if before_path.exists():
            raise ValueError("Skill đã tồn tại")
        after = proposal.content
    elif proposal.change_type == "add_memory":
        lines = [line for line in proposal.content.splitlines() if line.strip()]
        if not lines:
            raise ValueError("Memory rỗng")
        prefix = before if not before or before.endswith("\n") else before + "\n"
        after = prefix + "\n".join(lines) + "\n"
    else:
        raise ValueError("change_type không hợp lệ")
    if not after.strip() or after.replace("\r\n", "\n") == before.replace("\r\n", "\n"):
        raise ValueError("Thay đổi rỗng")
    shutil.copytree(base_dir, out_dir)
    (out_dir / target).parent.mkdir(parents=True, exist_ok=True)
    (out_dir / target).write_text(after, encoding="utf-8", newline="\n")
    write_candidate_record(out_dir, proposal, before, after)
    return out_dir
