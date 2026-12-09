# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from fractions import Fraction
from math import comb

from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ.

    lock có tasks (map task_id sang sha256, protected, family), lock_hash,
    base_hash, cand_hash, evaluator_hash, budget_hash. Mọi vi phạm sau, và mọi
    dòng làm TraceRow.from_dict ném lỗi, đều gây EvidenceError:

    1. Mỗi nhánh có đúng tập task_id của lock, không thiếu, trùng hoặc thừa.
    2. split là "val", version là "v0" ở base và "v1" ở cand.
    3. config_hash bằng base_hash hoặc cand_hash theo nhánh; task_hash, family,
       protected khớp mục tác vụ; evaluator_hash, budget_hash, lock_hash khớp.
    4. usage.call_ids là list gồm 1 đến 3 phần tử khác nhau.
    5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id).
    6. pair_order: sắp task_id, cặp thứ i (từ 0) dùng hai số 2i và 2i+1. i chẵn
       thì v0 nhận 2i, i lẻ thì v1 nhận 2i. Ví dụ task a: v0=0, v1=1; task b:
       v1=2, v0=3.

    Ví dụ 39 trong 40 task_id là lỗi, CLI ghi ERROR và thoát 2.

    Xem docs/GUIDE.md § CP4, docs/CONTRACTS.md § Bằng chứng gate.
    """
    def fail(message):
        raise EvidenceError(message)

    try:
        tasks = lock["tasks"]
        expected = {key: lock[key] for key in ("lock_hash", "evaluator_hash", "budget_hash")}
        config = {"v0": lock["base_hash"], "v1": lock["cand_hash"]}
    except (KeyError, TypeError):
        fail("Khóa thiếu trường bắt buộc")
    if not isinstance(base, list) or not isinstance(cand, list):
        fail("Trace phải là danh sách dòng")
    ids = sorted(tasks)
    position = {task_id: i for i, task_id in enumerate(ids)}
    runs = set()
    for version, rows in (("v0", base), ("v1", cand)):
        seen = []
        for row in rows:
            try:
                trace = TraceRow.from_dict(row)
            except (TypeError, ValueError, KeyError, AttributeError) as exc:
                fail(f"Dòng trace {version} sai hợp đồng: {exc}")
            seen.append(trace.task_id)
            task = tasks.get(trace.task_id)
            if task is None:
                fail(f"Tác vụ ngoài khóa ở {version}: {trace.task_id}")
            if trace.split != "val" or trace.version != version:
                fail(f"Sai split hoặc version ở {version}: {trace.task_id}")
            if trace.config_hash != config[version]:
                fail(f"config_hash khác khóa ở {version}: {trace.task_id}")
            if (trace.task_hash != task.get("sha256") or trace.family != task.get("family")
                    or trace.protected != task.get("protected")):
                fail(f"Tác vụ khác mục đã khóa ở {version}: {trace.task_id}")
            for key, value in expected.items():
                if getattr(trace, key) != value:
                    fail(f"{key} khác khóa ở {version}: {trace.task_id}")
            call_ids = trace.usage.get("call_ids")
            if (not isinstance(call_ids, list) or not 1 <= len(call_ids) <= 3
                    or not all(isinstance(item, str) and item for item in call_ids) or len(set(call_ids)) != len(call_ids)):
                fail(f"usage.call_ids không hợp lệ ở {version}: {trace.task_id}")
            runs.add((trace.mode, trace.model, trace.seed, trace.run_id))
            i = position[trace.task_id]
            first = (version == "v0") == (i % 2 == 0)
            if trace.pair_order != (2 * i if first else 2 * i + 1):
                fail(f"pair_order sai ở {version}: {trace.task_id}")
        if len(seen) != len(set(seen)):
            fail(f"Trùng task_id ở {version}")
        if sorted(seen) != ids:
            fail(f"{version} có {len(seen)} tác vụ, khóa có {len(ids)}")
    if len(runs) != 1:
        fail("Hai nhánh khác mode, model, seed hoặc run_id")


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    after = {row["task_id"]: row for row in cand}
    table = {"n11": 0, "b": 0, "c": 0, "n00": 0, "c_protected": 0, "flips": []}
    for row in sorted(base, key=lambda item: item["task_id"]):
        before, now = row["passed"], after[row["task_id"]]["passed"]
        if before and now:
            table["n11"] += 1
        elif not before and not now:
            table["n00"] += 1
        else:
            direction = "b" if now else "c"
            is_protected = row["task_id"] in protected
            table[direction] += 1
            if direction == "c" and is_protected:
                table["c_protected"] += 1
            table["flips"].append({"task_id": row["task_id"], "family": row["family"],
                                   "direction": direction, "protected": is_protected})
    return table


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    if any(type(x) is not int or x < 0 for x in (b, c)):
        raise ValueError("b và c phải là số nguyên không âm")
    m = b + c
    if m == 0:
        return 1.0
    tail = Fraction(sum(comb(m, i) for i in range(min(b, c) + 1)), 2 ** m)
    return float(min(Fraction(1), 2 * tail))


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    eps = 1e-9  # thresholds include equality; absorb float noise in percentages
    gain = stats["b"] - stats["c"]
    reasons = []
    if gain < prereg["min_net_gain"]:
        reasons.append(f"min_net_gain: b − c = {gain} < {prereg['min_net_gain']}")
    if stats["c"] > prereg["max_broken"]:
        reasons.append(f"max_broken: c = {stats['c']} > {prereg['max_broken']}")
    if stats["c_protected"] > prereg["max_protected_broken"]:
        reasons.append(f"max_protected_broken: c_protected = {stats['c_protected']} > {prereg['max_protected_broken']}")
    if stats["critical"] > prereg["max_critical"]:
        reasons.append(f"max_critical: critical = {stats['critical']} > {prereg['max_critical']}")
    if stats["token_increase_pct"] > prereg["max_token_increase_pct"] + eps:
        reasons.append(f"max_token_increase_pct: Δtoken = {stats['token_increase_pct']:.2f} % > {prereg['max_token_increase_pct']} %")
    if prereg["require_significance"] and stats["p_value"] > prereg["alpha"] + eps:
        reasons.append(f"alpha: p = {stats['p_value']:.4f} > {prereg['alpha']}")
    return ("REJECT", reasons) if reasons else ("ACCEPT", [])
