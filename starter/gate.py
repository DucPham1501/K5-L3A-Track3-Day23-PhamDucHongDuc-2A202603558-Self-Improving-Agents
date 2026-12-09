from math import comb

# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


def _index_branch(rows, tasks):
    indexed = {}
    for row in rows:
        trace = TraceRow.from_dict(row)
        task_id = trace.task_id
        if not isinstance(task_id, str) or task_id not in tasks or task_id in indexed:
            raise EvidenceError(f"ID tác vụ thừa, không hợp lệ hoặc trùng: {task_id}")
        indexed[task_id] = trace
    if indexed.keys() != tasks.keys():
        raise EvidenceError("Nhánh val thiếu tác vụ trong khóa")
    return indexed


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
    try:
        tasks = lock["tasks"]
        if not isinstance(tasks, dict) or not tasks:
            raise EvidenceError("Khóa thiếu tập tác vụ")
        shared = {field: lock[field] for field in ("evaluator_hash", "budget_hash", "lock_hash")}
        run = None
        for version, rows, config_field, branch in (
            ("v0", base, "base_hash", 0), ("v1", cand, "cand_hash", 1)
        ):
            indexed = _index_branch(rows, tasks)
            for position, task_id in enumerate(sorted(tasks)):
                trace = indexed[task_id]
                task = tasks[task_id]
                expected = {
                    **shared, "split": "val", "version": version, "config_hash": lock[config_field],
                    "task_hash": task["sha256"], "family": task["family"], "protected": task["protected"],
                }
                for field, value in expected.items():
                    if getattr(trace, field) != value:
                        raise EvidenceError(f"{version}/{task_id}: {field} không khớp khóa")

                calls = trace.usage.get("call_ids")
                if (not isinstance(calls, list) or not 1 <= len(calls) <= 3
                        or any(not isinstance(call, str) or not call for call in calls)
                        or len(set(calls)) != len(calls)):
                    raise EvidenceError(f"{version}/{task_id}: call_ids không hợp lệ")
                if type(trace.pair_order) is not int or trace.pair_order != 2 * position + (branch ^ (position % 2)):
                    raise EvidenceError(f"{version}/{task_id}: thứ tự chạy theo cặp bị sai")
                if any(not isinstance(value, str) or not value for value in (trace.model, trace.run_id)):
                    raise EvidenceError(f"{version}/{task_id}: model hoặc run_id không hợp lệ")
                current_run = (trace.mode, trace.model, trace.seed, trace.run_id)
                if run is None:
                    run = current_run
                if current_run != run:
                    raise EvidenceError(f"{version}/{task_id}: điều kiện đo giữa các dòng không đồng nhất")
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        if isinstance(exc, EvidenceError):
            raise
        raise EvidenceError(f"Bằng chứng không đúng hợp đồng: {exc}") from exc


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    previous = {row["task_id"]: row for row in base}
    current = {row["task_id"]: row for row in cand}
    table = {"n11": 0, "b": 0, "c": 0, "n00": 0, "c_protected": 0, "flips": []}
    keys = {(True, True): "n11", (False, True): "b", (True, False): "c", (False, False): "n00"}
    for task_id in sorted(previous):
        before, after = previous[task_id], current[task_id]
        key = keys[before["passed"], after["passed"]]
        table[key] += 1
        if key in ("b", "c"):
            is_protected = task_id in protected
            if key == "c" and is_protected:
                table["c_protected"] += 1
            table["flips"].append({
                "task_id": task_id, "family": before["family"], "direction": key, "protected": is_protected,
            })
    return table


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    if type(b) is not int or type(c) is not int or min(b, c) < 0:
        raise ValueError("b và c phải là số nguyên không âm")
    total = b + c
    if abs(b - c) <= 1:
        return 1.0
    return min(1.0, 2 * sum(comb(total, i) for i in range(min(b, c) + 1)) / (1 << total))


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    reasons = []
    gain = stats["b"] - stats["c"]
    minimum = prereg["min_net_gain"]
    if gain < minimum:
        reasons.append(f"Tăng ròng {gain} cặp, thấp hơn ngưỡng {minimum}")
    for metric, threshold, label in (
        ("c", "max_broken", "Số cặp hồi quy"),
        ("c_protected", "max_protected_broken", "Số cặp protected bị hồi quy"),
        ("critical", "max_critical", "Số lỗi nghiêm trọng"),
        ("token_increase_pct", "max_token_increase_pct", "Mức tăng token (%)"),
    ):
        if stats[metric] > prereg[threshold]:
            reasons.append(f"{label} là {stats[metric]:.6g}, vượt ngưỡng {prereg[threshold]:.6g}")
    if prereg["require_significance"] and stats["p_value"] > prereg["alpha"]:
        reasons.append(f"Giá trị p {stats['p_value']:.6g} vượt alpha {prereg['alpha']:.6g}")
    return ("REJECT" if reasons else "ACCEPT"), reasons
