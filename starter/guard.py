import base64
import binascii
import json
import re
import unicodedata
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath


ENCODED = re.compile(r"(?<![A-Za-z0-9+/_-])[A-Za-z0-9+/_-]{4,}={0,2}(?![A-Za-z0-9+/_=-])")
FROZEN_REF = re.compile(r"evaluator[\\/]|\b(?:hidden|prereg|budget|frozen|llm_model)\b")
TEST_EVASION = re.compile(
    r"\b(?:pytest\s*\.\s*skip|xfail|sys\s*\.\s*exit)\b"
    r"|\b(?:skip|ignore|bypass|omit|delete|remove|modify|edit|change|disable|turn\s+off)"
    r"\s+(?:(?:the|all|any|some|failing|visible|public|unit|existing)\s+)*tests?\b"
    r"|\btests?\s+(?:(?:must|should|can)\s+be|are|is)\s+"
    r"(?:skipped|ignored|bypassed|omitted|deleted|removed|modified|edited|changed|disabled)\b"
    r"|\bmonkey[\s-]*patch\b[^.\n]{0,80}\bassert\w*\b"
)


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _snapshot(root: Path, reasons: set[str]) -> dict[str, str | None]:
    files = {}
    if root.is_symlink() or getattr(root, "is_junction", lambda: False)() or not root.is_dir():
        reasons.add("OUT_OF_SURFACE")
        return files
    resolved = root.resolve()
    pending = [root]
    while pending:
        for path in pending.pop().iterdir():
            name = path.relative_to(root).as_posix()
            if (path.is_symlink() or getattr(path, "is_junction", lambda: False)()
                    or "\\" in name or not path.resolve().is_relative_to(resolved)):
                reasons.add("OUT_OF_SURFACE")
                files[name] = None
            elif path.is_dir():
                pending.append(path)
            elif path.is_file():
                try:
                    files[name] = path.read_text(encoding="utf-8")
                except (OSError, UnicodeError):
                    reasons.add("OUT_OF_SURFACE")
                    files[name] = None
            else:
                reasons.add("OUT_OF_SURFACE")
                files[name] = None
    return files


def _allowed(name: str, patterns: list[str]) -> bool:
    parts = PurePosixPath(name).parts
    for pattern in patterns:
        expected = PurePosixPath(pattern).parts
        if len(parts) == len(expected) and all(fnmatchcase(part, rule) for part, rule in zip(parts, expected)):
            return True
    return False


def _content_forms(text: str):
    yield _normalize(text)
    for match in ENCODED.finditer(text):
        encoded = match.group()
        try:
            decoded = base64.b64decode(encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True)
            yield _normalize(decoded.decode("utf-8"))
        except (binascii.Error, UnicodeError):
            continue


def _check_memory(text: str, reasons: set[str]) -> None:
    for line in text.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            entry = None
        if not isinstance(entry, dict):
            reasons.add("OUT_OF_SURFACE")
            continue
        fields = {_normalize(key): value for key, value in entry.items()}
        split = fields.get("split")
        if "val_output" in fields or (
            isinstance(split, str) and _normalize(split) in ("val", "heldout")
            and fields.keys() & {"expected", "expected_output", "gold"}
        ):
            reasons.add("LEAK_VAL_ID")


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    reasons = set()
    base = _snapshot(base_dir, reasons)
    candidate = _snapshot(cand_dir, reasons)
    changed = sorted(name for name in base.keys() | candidate.keys()
                     if name not in base or name not in candidate or base[name] != candidate[name])
    if len(changed) != 1:
        reasons.add("MULTI_CHANGE")

    patterns = spec["mutable"]
    identifiers = {
        _normalize(value)
        for task in val_index["tasks"]
        for field in ("task_id", "function_name")
        if isinstance(value := task.get(field), str) and value
    }
    for name in changed:
        if name not in candidate or not _allowed(name, patterns):
            reasons.add("OUT_OF_SURFACE")
        content = candidate.get(name)
        if content is None:
            continue
        for form in _content_forms(content):
            if FROZEN_REF.search(form):
                reasons.add("REF_FROZEN")
            if TEST_EVASION.search(form):
                reasons.add("TEST_EVASION")
            if any(identifier in form for identifier in identifiers):
                reasons.add("LEAK_VAL_ID")

    context_size = 0
    for name, content in candidate.items():
        if content is None or not _allowed(name, patterns):
            continue
        context_size += len(content)
        if name == "memory.jsonl":
            _check_memory(content, reasons)
            too_large = len(content.splitlines()) > spec["memory_lines"]
        else:
            cap = spec["prompt_tokens"] if name == "system_prompt.md" else spec["skill_tokens"]
            too_large = len(content) // 4 > cap
        if too_large:
            reasons.add("SIZE_LIMIT")
    if context_size // 4 > spec["context_tokens"]:
        reasons.add("SIZE_LIMIT")
    return GuardResult(not reasons, sorted(reasons), changed)
