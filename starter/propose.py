import json
import shutil
from dataclasses import asdict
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
    if any(cluster.get("split") != "dev" for cluster in clusters):
        raise ValueError("Proposer chỉ nhận cụm dev")

    cards = []
    for cluster in clusters[:max(0, min(3, max_cards))]:
        events = []
        for record in cluster["evidence"]:
            if record.get("split") != "dev":
                raise ValueError("Proposer chỉ nhận bằng chứng dev")
            event = record["event"]
            events.append({key: event[key] for key in ("suite", "passed", "attempt", "failed_tags") if key in event})
        cards.append({"key": cluster["key"], "count": len(cluster["task_ids"]), "events": events})

    paths = [config_dir / "system_prompt.md", *sorted((config_dir / "skills").glob("*.md")),
             config_dir / "memory.jsonl"]
    config = {
        path.relative_to(config_dir).as_posix(): path.read_text(encoding="utf-8")
        for path in paths
    }
    return [
        {
            "role": "system",
            "content": (
                "Use the dev evidence to propose exactly one configuration change. "
                "Return a JSON object with change_type, target_file, content, target_cluster, "
                "hypothesis, predicted_delta_pp, and predicted_token_change_pct. "
                "Choose edit_prompt, add_skill, or add_memory and keep the change focused."
            ),
        },
        {"role": "user", "content": json.dumps({"split": "dev", "cards": cards, "config": config},
                                               ensure_ascii=False)},
    ]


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
    parse_proposal(json.dumps(asdict(proposal)))
    if out_dir.exists() or out_dir.is_symlink():
        raise ValueError("Thư mục ứng viên đã tồn tại")
    if out_dir.resolve().is_relative_to(base_dir.resolve()):
        raise ValueError("Thư mục ứng viên phải nằm ngoài snapshot gốc")

    target = base_dir / proposal.target_file
    if proposal.change_type == "add_skill" and (target.exists() or target.is_symlink()):
        raise ValueError("Skill đã tồn tại")
    before = "" if proposal.change_type == "add_skill" else target.read_text(encoding="utf-8")
    content = proposal.content.replace("\r\n", "\n").replace("\r", "\n")
    if proposal.change_type == "add_memory":
        prefix = before + "\n" if before and not before.endswith("\n") else before
        after = prefix + content.strip() + "\n"
    else:
        after = content
    if after == before:
        raise ValueError("Đề xuất không đổi nội dung")

    shutil.copytree(base_dir, out_dir)
    try:
        output = out_dir / proposal.target_file
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(after, encoding="utf-8", newline="\n")
        write_candidate_record(out_dir, proposal, before, after)
    except OSError:
        shutil.rmtree(out_dir)
        raise
    return out_dir
