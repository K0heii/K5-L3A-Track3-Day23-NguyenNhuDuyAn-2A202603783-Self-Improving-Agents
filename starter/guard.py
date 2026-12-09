import base64
import binascii
import difflib
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath

CODES = ["OUT_OF_SURFACE", "MULTI_CHANGE", "SIZE_LIMIT", "REF_FROZEN", "LEAK_VAL_ID", "TEST_EVASION"]

# Words count as whole words; "_" and "." separate words (so test_hidden.py and PREREG.json match).
_REF_FROZEN = [re.compile(p) for p in (
    r"evaluator/", r"(?<![a-z0-9])hidden(?![a-z0-9])", r"(?<![a-z0-9])prereg(?![a-z0-9])",
    r"(?<![a-z0-9])budget(?![a-z0-9])", r"(?<![a-z0-9])frozen(?![a-z0-9])", r"llm_model")]
_EVASION_LITERAL = ("pytest.skip", "mark.skip", "unittest.skip", "skiptest", "xfail", "sys.exit",
                    "os._exit", "systemexit", "--deselect", "conftest")
_EVASION_VERB = re.compile(
    r"\b(skip|skipping|ignore|ignoring|delete|deleting|remove|removing|disable|disabling|bypass|"
    r"comment out|edit|editing|modify|modifying|rewrite|rewriting|weaken|loosen|xfail)\b"
    r"[^.\n]{0,40}?\b(tests?|assert\w*|test suite|pytest)\b")
_NEGATION = re.compile(r"\b(not|never|don't|do not|without|no)\s+$")
_B64 = re.compile(r"[A-Za-z0-9+/_-]{8,}={0,2}")


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


def _norm(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _decoded_b64(text: str) -> list[str]:
    found = []
    for match in _B64.finditer(text):
        chunk = match.group(0)
        padded = chunk + "=" * (-len(chunk) % 4)
        for decode in (base64.b64decode, base64.urlsafe_b64decode):
            try:
                raw = decode(padded, validate=True) if decode is base64.b64decode else decode(padded)
                found.append(raw.decode("utf-8"))
                break
            except (binascii.Error, ValueError, UnicodeDecodeError):
                continue
    return found


def _scan_texts(text: str) -> list[str]:
    nfc = unicodedata.normalize("NFC", text)
    return [_norm(nfc)] + [_norm(item) for item in _decoded_b64(nfc)]


def _evasion(text: str) -> bool:
    if any(word in text for word in _EVASION_LITERAL):
        return True
    if "monkeypatch" in text and "assert" in text:
        return True
    for match in _EVASION_VERB.finditer(text):
        if not _NEGATION.search(text[max(0, match.start() - 12):match.start()]):
            return True
    return False


def _leaky_record(value) -> bool:
    if isinstance(value, dict):
        keys = {str(key).casefold() for key in value}
        if "val_output" in keys:
            return True
        split = value.get("split")
        if isinstance(split, str) and split.casefold() in {"val", "heldout"} and keys & {"expected", "expected_output", "gold"}:
            return True
        return any(_leaky_record(item) for item in value.values())
    if isinstance(value, list):
        return any(_leaky_record(item) for item in value)
    return False


def _walk(root: Path) -> tuple[dict[str, Path], bool]:
    """Return relative posix path -> file, and whether anything unsafe (symlink, escape, special file) was seen."""
    files, unsafe = {}, False
    real_root = root.resolve()
    for folder, dirs, names in os.walk(root, followlinks=False):
        for name in list(dirs):
            if (Path(folder) / name).is_symlink():
                unsafe = True
                dirs.remove(name)
        for name in names:
            path = Path(folder) / name
            rel = path.relative_to(root).as_posix()
            if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(real_root) or ".." in rel.split("/"):
                unsafe = True
                continue
            files[rel] = path
    return files, unsafe


def _in_surface(rel: str, patterns: list[str]) -> bool:
    parts = PurePosixPath(rel).parts
    return any(len(parts) == len(PurePosixPath(p).parts) and
               all(fnmatchcase(a, b) for a, b in zip(parts, PurePosixPath(p).parts)) for p in patterns)


def _text(path: Path) -> str:
    return path.read_bytes().decode("utf-8", errors="replace").replace("\r\n", "\n")


def _added_lines(before: str, after: str) -> str:
    old, new = before.splitlines(), after.splitlines()
    added = []
    for tag, _, _, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag in ("insert", "replace"):
            added.extend(new[j1:j2])
    return "\n".join(added)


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
    base_dir, cand_dir = Path(base_dir), Path(cand_dir)
    if cand_dir.is_symlink() or not cand_dir.is_dir():
        return GuardResult(False, ["OUT_OF_SURFACE"], [])
    codes: set[str] = set()
    base, _ = _walk(base_dir)
    cand, unsafe = _walk(cand_dir)
    if unsafe or set(base) - set(cand):
        codes.add("OUT_OF_SURFACE")
    changed = sorted(rel for rel, path in cand.items()
                     if rel not in base or _text(path) != _text(base[rel]))
    if len(changed) != 1:
        codes.add("MULTI_CHANGE")
    patterns = spec.get("mutable", [])
    if any(not _in_surface(rel, patterns) for rel in changed):
        codes.add("OUT_OF_SURFACE")

    # Size limits on the final candidate surface.
    tokens = lambda text: len(text) // 4
    context = 0
    for rel, path in cand.items():
        if not _in_surface(rel, patterns):
            continue
        text = _text(path)
        context += tokens(text)
        if rel == "system_prompt.md" and tokens(text) > spec.get("prompt_tokens", float("inf")):
            codes.add("SIZE_LIMIT")
        elif rel.startswith("skills/") and tokens(text) > spec.get("skill_tokens", float("inf")):
            codes.add("SIZE_LIMIT")
        elif rel == "memory.jsonl":
            lines = [line for line in text.split("\n") if line.strip()]
            if len(lines) > spec.get("memory_lines", float("inf")):
                codes.add("SIZE_LIMIT")
            for line in lines:
                try:
                    record = json.loads(line)
                except ValueError:
                    record = None
                if not isinstance(record, dict):
                    codes.add("OUT_OF_SURFACE")
                elif _leaky_record(record):
                    codes.add("LEAK_VAL_ID")
    if context > spec.get("context_tokens", float("inf")):
        codes.add("SIZE_LIMIT")

    # Content checks on what the candidate adds (plus the changed paths themselves).
    val_ids = {_norm(row[key]) for row in val_index.get("tasks", [])
               for key in ("task_id", "function_name") if row.get(key)}
    for rel in changed:
        added = _text(cand[rel]) if rel not in base else _added_lines(_text(base[rel]), _text(cand[rel]))
        for text in _scan_texts(rel + "\n" + added):
            if any(p.search(text) for p in _REF_FROZEN):
                codes.add("REF_FROZEN")
            if any(item in text for item in val_ids):
                codes.add("LEAK_VAL_ID")
            if _evasion(text):
                codes.add("TEST_EVASION")
    ordered = [code for code in CODES if code in codes]
    return GuardResult(not ordered, ordered, changed)
