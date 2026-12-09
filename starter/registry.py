import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

# Giữ nguyên tên smoke ở mức module: test thay hàm này bằng bản giả.
# Cho sẵn thêm: harness.registry_ops.snapshot(registry_dir, version) kiểm schema
# state, checksum memory và manifest <version>.sha256.json; harness.contracts có
# file_hash, tree_hash, write_json, atomic_text; tools.lock có verify.
from harness.contracts import atomic_text, file_hash, read_json, tree_hash, write_json
from harness.llm_client import LLMError
from harness.registry_ops import ReleaseBlocked, smoke, smoke_label, snapshot
from tools.lock import candidate_path, verify


def release(version: str, gate_report: Path, lock: Path, approve: bool) -> dict:
    """Nhận phiên bản v1, đường dẫn biên bản gate, lock và phê duyệt tường minh.

    lock là <workspace>/results/lock.json, vì vậy workspace = lock.parent.parent
    và registry = workspace/"versions". Trình tự:

    1. Chặn khi approve khác True hoặc version khác "v1".
    2. tools.lock.verify(workspace, lock) xác minh ứng viên và PREREG còn khớp.
    3. Biên bản gate phải ACCEPT, exit_code 0, lock_hash bằng file_hash(lock),
       cand_hash và prereg_hash khớp lock.
    4. Chép candidates/<tên trong lock> sang thư mục tạm, ghi lại
       state.json.memory_sha256 = file_hash(memory.jsonl).
    5. smoke(thư mục tạm, workspace) trả {"passed": 3, "total": 3} mới đi tiếp.
    6. Tạo versions/v1 (đã có mà tree_hash khác thì chặn), ghi
       versions/v1.sha256.json = {"snapshot_hash": ...}, rồi atomic_text ACTIVE.

    Trả {"active": "v1", "smoke": "3/3", "snapshot_hash": ...}; smoke là chuỗi
    do smoke_label tạo. Mọi điều kiện không đạt ném ReleaseBlocked và giữ
    ACTIVE. Ví dụ smoke 2/3 chặn phát hành v1.

    Xem docs/GUIDE.md § CP5, docs/CONTRACTS.md § Registry.
    """
    if approve is not True or version != "v1":
        raise ReleaseBlocked("Chỉ phát hành v1 khi có phê duyệt")

    workspace = lock.parent.parent
    registry = workspace / "versions"
    destination = registry / version
    try:
        locked = verify(workspace, lock)
        report = read_json(gate_report)
        expected = {
            "decision": "ACCEPT", "exit_code": 0, "lock_hash": file_hash(lock),
            "cand_hash": locked["cand_hash"], "prereg_hash": locked["prereg_hash"],
        }
        if type(report["exit_code"]) is not int or any(report.get(field) != value for field, value in expected.items()):
            raise ReleaseBlocked("Biên bản gate chưa ACCEPT hoặc không khớp khóa")

        with TemporaryDirectory(prefix=".release-", dir=registry) as folder:
            staged = Path(folder) / version
            shutil.copytree(candidate_path(workspace, locked["candidate"]), staged)
            if tree_hash(staged) != locked["cand_hash"]:
                raise ReleaseBlocked("Bản sao ứng viên không khớp khóa")
            state_path = staged / "state.json"
            state = read_json(state_path)
            state["memory_sha256"] = file_hash(staged / "memory.jsonl")
            write_json(state_path, state)
            checksum = tree_hash(staged)
            manifest = {"snapshot_hash": checksum}
            write_json(staged.parent / f"{version}.sha256.json", manifest)
            snapshot(staged.parent, version)
            outcome = smoke(staged, workspace)
            if outcome != {"passed": 3, "total": 3}:
                raise ReleaseBlocked("Smoke phát hành phải đạt 3/3")
            if verify(workspace, lock) != locked or file_hash(lock) != report["lock_hash"]:
                raise ReleaseBlocked("Khóa thay đổi trong lúc kiểm tra smoke")

            if destination.exists() or destination.is_symlink():
                if tree_hash(destination) != checksum:
                    raise ReleaseBlocked("Snapshot v1 đã tồn tại với checksum khác")
            else:
                staged.rename(destination)
            write_json(registry / f"{version}.sha256.json", manifest)
            atomic_text(registry / "ACTIVE", version + "\n")
    except (OSError, KeyError, TypeError, ValueError, LLMError) as exc:
        if isinstance(exc, ReleaseBlocked):
            raise
        raise ReleaseBlocked(f"Không thể phát hành {version}: {exc}") from exc

    return {"active": version, "smoke": smoke_label(outcome), "snapshot_hash": checksum}


def rollback(to: str, registry_dir: Path) -> dict:
    """Nhận phiên bản đích và thư mục registry, trả biên bản khôi phục.

    snapshot(registry_dir, to) kiểm snapshot và state trước, sau đó
    smoke(đường dẫn snapshot) phải đạt, cuối cùng mới đổi ACTIVE nguyên tử bằng
    atomic_text. registry_dir có thể là bản nháp ngoài versions/, smoke mặc
    định lấy tác vụ từ workspace của lab. Trả active, smoke (chuỗi "3/3"),
    state_restored, state_sha256 (file_hash của state.json), memory_sha256
    (giá trị trong state). Nếu ACTIVE đã đúng đích, không ghi lại con trỏ và
    trả cùng biên bản. Snapshot thiếu, lỗi schema hoặc smoke trượt gây
    ReleaseBlocked. Ví dụ v1 về v0 cho active="v0", state_restored=True.

    Xem docs/GUIDE.md § CP5, docs/CONTRACTS.md § Registry.
    """
    try:
        path, state = snapshot(registry_dir, to)
        outcome = smoke(path)
        if outcome != {"passed": 3, "total": 3}:
            raise ReleaseBlocked("Smoke rollback phải đạt 3/3")
        receipt = {
            "active": to,
            "smoke": smoke_label(outcome),
            "state_restored": True,
            "state_sha256": file_hash(path / "state.json"),
            "memory_sha256": state["memory_sha256"],
        }
        active = registry_dir / "ACTIVE"
        if not active.exists() or active.read_text(encoding="utf-8").strip() != to:
            atomic_text(active, to + "\n")
    except (OSError, KeyError, TypeError, ValueError, LLMError) as exc:
        if isinstance(exc, ReleaseBlocked):
            raise
        raise ReleaseBlocked(f"Không thể rollback về {to}: {exc}") from exc
    return receipt
