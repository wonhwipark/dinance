#!/usr/bin/env python3
"""3-AI 오케스트레이터 — Gemini · GPT(Codex) · Claude Code 를 CLI 로 순서대로 실행한다.

    python scripts/cowork_run.py --ideate
    python scripts/cowork_run.py --slug <이름> --topic "<주제>" --push

표준 라이브러리만 쓴다. 각 AI CLI 는 비대화형으로 호출하고, 프롬프트는 **stdin** 으로 넘긴다
(Windows 명령줄 길이 제한과 인용 문제를 피하기 위해서다).

설계 원칙
  - 실제 CLI 의 `--help` 를 읽어 필요한 플래그가 있는지 확인한 뒤에만 실행한다(probe).
  - 읽기 전용 호출(아이디어 발굴)과 쓰기 호출(파이프라인)의 권한을 분리한다.
  - git 은 이 스크립트만 만진다. AI 에게 commit/push 를 금지한다.
  - `--push` 는 명시했을 때만 동작하고, 커밋 전에 비밀값을 검사한다.
  - 테스트 통과 여부는 AI 의 말이 아니라 이 스크립트가 직접 pytest 를 돌려 판단한다.

종료 코드: 0 성공 / 1 단계 실패 / 2 사용법·환경 / 3 채택 후보 없음 /
           4 판정이 '중단 권장' / 5 테스트 실패 / 130 중단
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

# 콘솔·파이프 인코딩이 cp949 같은 비 UTF-8 이어도 '—', '✓' 같은 문자 때문에 죽지 않게 한다.
# 인코딩은 그대로 두고 표현할 수 없는 문자만 대체한다. (main() 은 추가로 UTF-8 로 맞춘다)
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors="replace")
    except (AttributeError, OSError, ValueError):
        pass

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / ".cowork" / "runs"
BOARD = ROOT / ".cowork" / "BOARD.md"
DECISIONS = ROOT / ".cowork" / "DECISIONS.md"
IDEATION = ROOT / ".cowork" / "ideation"

SLUG_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,38}[a-z0-9])$")
STAGES = ["gemini", "gpt", "claude"]
AI_LABEL = {"gemini": "Gemini", "gpt": "GPT(Codex)", "claude": "Claude Code"}
GATE_QUESTION = "기획서 작성 완료. Claude Code로 MVP 구현을 진행할까요? [y/N] "

EXIT_STAGE, EXIT_USAGE, EXIT_NO_PICK, EXIT_STOPPED, EXIT_TESTS = 1, 2, 3, 4, 5

SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"AIza[A-Za-z0-9_-]{30,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
]


def load_env_file(path: Path) -> dict:
    """`.env` 파일을 읽어 KEY=VALUE 쌍만 파싱한다. 파일이 없으면 빈 dict.

    python-dotenv 를 쓰지 않는다(표준 라이브러리만 쓴다는 설계 원칙). 주석(#)과 빈 줄은 건너뛰고,
    값을 감싼 단일/이중 인용부호만 벗긴다. 이 결과는 `os.environ` 을 덮어쓰지 않는 **기본값**으로만
    쓴다 — 실제로 설정된 환경변수가 항상 우선한다.

    이 로더가 필요한 이유(2026-12-13 진단): Gemini CLI 는 `~/.gemini/settings.json` 에서
    `gemini-api-key` 인증을 선택하고 있었지만, `GEMINI_API_KEY` 는 Windows **사용자** 환경변수로만
    등록돼 있었다. 이 저장소를 다루는 긴 수명의 프로세스(터미널·에디터·이 오케스트레이터를 띄운
    셸)는 그 변수가 등록되기 전에 이미 시작돼 있어서 `os.environ` 에 전혀 들어있지 않았다. 그 결과
    Gemini 호출마다 인증이 비는 상태로 나갔고, 인증 없는 상태에서 CLI 가 보이는 동작이 들쭉날쭉해서
    (어떤 호출은 빠르게 레이트리밋 오류를 내고, 어떤 호출은 아무 출력도 없이 수십 분~수 시간을
    조용히 멈췄다) 1~3시간 멈춤의 실제 근본 원인이었다. `.env` 를 직접 읽어 주입하면 이 프로세스가
    언제 시작됐는지와 무관하게 매 호출에 유효한 키가 들어간다.
    """
    out: dict = {}
    try:
        # utf-8-sig: 윈도 도구(PowerShell Set-Content -Encoding utf8 등)가 자주 붙이는 BOM을
        # 첫 줄의 키 이름에 섞여 들어가지 않게 벗긴다. BOM이 없는 파일도 그대로 읽힌다.
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return out
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            out[key] = value
    return out


# ──────────────────────────────────────────────────────────────────────────────
# CLI 정의와 probe
# ──────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class CliSpec:
    key: str                 # gemini | gpt | claude
    binary: str
    install: str
    help_args: tuple
    required: tuple          # --help 출력에 있어야 하는 토큰
    verified: bool           # 이 PC 에서 --help 로 직접 확인했는가


CLIS = {
    "gemini": CliSpec(
        "gemini", "gemini",
        "npm install -g @google/gemini-cli   (설치 후 `gemini` 를 한 번 실행해 로그인)",
        ("--help",), ("--prompt",), verified=False),
    "gpt": CliSpec(
        "gpt", "codex",
        "npm install -g @openai/codex   (설치 후 `codex login`)",
        ("exec", "--help"), ("--sandbox", "--output-last-message", "--cd"), verified=True),
    "claude": CliSpec(
        "claude", "claude",
        "winget install Anthropic.ClaudeCode   또는   npm install -g @anthropic-ai/claude-code",
        ("--help",), ("--print", "--permission-mode", "--allowedTools", "--disallowedTools"),
        verified=True),
}

_probe_cache: dict = {}


def resolve(spec: CliSpec):
    return shutil.which(spec.binary)


def probe(spec: CliSpec) -> dict:
    """설치 여부와 필요한 플래그 존재 여부를 확인한다. 결과는 캐시한다."""
    if spec.key in _probe_cache:
        return _probe_cache[spec.key]
    info = {"path": resolve(spec), "missing": [], "help": "", "error": None}
    if info["path"] is None:
        _probe_cache[spec.key] = info
        return info
    try:
        proc = subprocess.run([info["path"], *spec.help_args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=45, cwd=ROOT)
        info["help"] = (proc.stdout or "") + (proc.stderr or "")
        info["missing"] = [t for t in spec.required if t not in info["help"]]
    except (OSError, subprocess.TimeoutExpired) as exc:
        info["error"] = f"{type(exc).__name__}: {exc}"
    _probe_cache[spec.key] = info
    return info


def ensure_clis(keys, *, dry: bool) -> None:
    """필요한 CLI 가 모두 쓸 수 있는지 확인한다. 아니면 설치 안내를 출력하고 종료한다."""
    problems = []
    for key in keys:
        spec = CLIS[key]
        info = probe(spec)
        if info["path"] is None:
            problems.append((spec, "설치되어 있지 않다"))
        elif info["error"]:
            problems.append((spec, f"--help 실행 실패 ({info['error']})"))
        elif info["missing"]:
            problems.append((spec, "이 버전에 필요한 플래그가 없다: " + ", ".join(info["missing"])))
    if not problems:
        return
    print("\n필요한 AI CLI 를 사용할 수 없다.\n", file=sys.stderr)
    for spec, why in problems:
        print(f"  ✗ {AI_LABEL[spec.key]}  ({spec.binary}) — {why}", file=sys.stderr)
        print(f"      설치: {spec.install}", file=sys.stderr)
    print("\n설치한 뒤 `python scripts/cowork_run.py --check` 로 다시 확인하세요.", file=sys.stderr)
    if dry:
        print("(--dry-run 이므로 계속 진행한다. 실제 실행에서는 여기서 멈춘다.)", file=sys.stderr)
        return
    raise SystemExit(EXIT_USAGE)


def gemini_write_flags(help_text: str) -> list:
    """승인 방식 플래그를 --help 에서 찾는다. 없으면 빈 목록(쓰기 불가)."""
    if "auto_edit" in help_text:
        return ["--approval-mode", "auto_edit"]
    if "--yolo" in help_text:
        return ["--yolo"]
    return []


WRITE_TOOLS = ",".join([
    "Read", "Write", "Edit", "Glob", "Grep",
    "Bash(python *)", "Bash(python3 *)", "Bash(py *)", "Bash(pytest *)",
    "Bash(ls *)", "Bash(mkdir *)", "Bash(git status*)", "Bash(git diff*)",
])
NO_GIT_WRITE = "Bash(git push*),Bash(git commit*),Bash(git add*),Bash(git reset*),Bash(git checkout*)"
READ_DENY = "Bash,PowerShell,Write,Edit,NotebookEdit"


def build_argv(key: str, *, write: bool, out_file: Path | None = None) -> list:
    """AI 별 비대화형 명령. 프롬프트는 stdin 으로 넘기므로 여기에 넣지 않는다."""
    spec = CLIS[key]
    path = probe(spec)["path"] or spec.binary

    if key == "claude":
        argv = [path, "-p"]
        model = os.environ.get("COWORK_CLAUDE_MODEL")
        if model:
            argv += ["--model", model]
        if write:
            argv += ["--permission-mode", "acceptEdits", "--allowedTools", WRITE_TOOLS,
                     "--disallowedTools", NO_GIT_WRITE]
        else:
            argv += ["--permission-mode", "dontAsk", "--allowedTools", "Read,Glob,Grep",
                     "--disallowedTools", READ_DENY]
        return argv

    if key == "gpt":
        argv = [path, "exec", "-C", str(ROOT), "-s", "workspace-write" if write else "read-only",
                "--color", "never"]
        model = os.environ.get("COWORK_CODEX_MODEL")
        if model:
            argv += ["-m", model]
        if out_file is not None:
            argv += ["-o", str(out_file)]
        return argv + ["-"]

    # gemini — 이 PC 에 없어 플래그는 --help probe 결과에 맞춰 고른다
    argv = [path, "-p", "Follow the instructions given on stdin."]
    if "--skip-trust" in probe(spec)["help"]:
        # 폴더가 신뢰되지 않으면 gemini 가 승인 모드를 강제로 default 로 낮춰 쓰기 단계가 무력화된다.
        # 전역 설정을 바꾸지 않고 이 호출에 한해 작업 폴더를 신뢰한다.
        argv.append("--skip-trust")
    if not write:
        # 읽기 단계: 파일을 바꾸지 못하게 plan(읽기 전용) 모드를 명시한다. --help 에 있을 때만 쓴다.
        if "plan" in probe(spec)["help"] and "--approval-mode" in probe(spec)["help"]:
            argv += ["--approval-mode", "plan"]
    if write:
        info = probe(spec)
        flags = gemini_write_flags(info["help"])
        if not flags and info["path"] is None:
            # 미설치: ensure_clis 가 실제 실행을 이미 막았으므로 여기는 --dry-run 에서만 온다.
            # 미리보기용 자리표시이며 실제 --help 로 확인되지 않은 값이다.
            flags = ["--approval-mode", "auto_edit"]
        if not flags:
            raise StageError("gemini --help 에서 승인 방식 플래그(--approval-mode auto_edit / --yolo)를 "
                             "찾지 못해 파일 쓰기 단계를 실행할 수 없다. gemini 버전을 확인하세요.")
        argv += flags
    return argv


class StageError(RuntimeError):
    pass


@dataclass
class Ctx:
    dry: bool
    timeout: int
    run_dir: Path
    counter: int = 0


# 할당량/레이트리밋 자동 대기. 2026-12-12 에 Gemini 무료 등급(분당 5회)에서 실제로 겪었다.
# 패턴은 그날 관찰한 문구("429", "RetryableQuotaError", "Quota exceeded")에 다른 공급자의
# 흔한 표현을 더했다. 과도하게 넓히면 진짜 오류까지 재시도하게 되므로 429/레이트리밋 계열로 좁혀 둔다.
QUOTA_PATTERN = re.compile(r"\b429\b|RetryableQuotaError|Quota exceeded|rate[ _-]?limit|too many requests",
                           re.IGNORECASE)
_RETRY_SECONDS_PATTERNS = (
    re.compile(r"retry in\s+([\d.]+)\s*s", re.IGNORECASE),
    re.compile(r"retry after\s+(\d+)\s*s", re.IGNORECASE),
)
MAX_QUOTA_ATTEMPTS = 6          # 첫 시도 포함. 즉 최대 5회 재시도
MAX_QUOTA_WAIT_TOTAL = 20 * 60  # 대기만으로 20분을 넘기지 않는다
DEFAULT_QUOTA_BACKOFF = (15, 30, 60, 120, 180)  # 안내 문구에 숫자가 없을 때 쓰는 표(시도 순서대로)
QUOTA_WAIT_MARGIN = 2.0         # 안내된 초에 여유를 더해, 경계에서 바로 재시도해 또 걸리는 것을 피한다


def _extract_retry_seconds(text: str) -> float | None:
    for pat in _RETRY_SECONDS_PATTERNS:
        m = pat.search(text)
        if m:
            try:
                return float(m.group(1))
            except ValueError:
                continue
    return None


@dataclass
class _ProcResult:
    returncode: int
    stdout: str
    stderr: str


def _kill_process_tree(pid: int) -> None:
    """프로세스와 그 자식 전체를 강제 종료한다.

    Windows 에서 `subprocess.run(timeout=...)`은 직접 자식(예: node.exe 래퍼)만 죽인다.
    그 자식이 또 자식(예: 실제 작업하는 node)을 띄워 같은 출력 파이프를 붙들고 있으면,
    직접 자식이 죽어도 파이프가 안 닫혀 부모의 읽기 대기가 끝나지 않는다. 2026-12-12~13 에
    Gemini CLI(gemini.CMD → node → node) 호출에서 실제로 1~3시간째 멈춘 손자 프로세스로
    관찰됐다(제 30분 타임아웃도 이 때문에 효과가 없었다). `taskkill /T`로 트리 전체를 끊는다.
    """
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, text=True,
                       timeout=15)
    else:
        try:                                    # 다른 OS 에서는 검증하지 않았다. 최선을 다할 뿐이다.
            os.kill(pid, 9)
        except OSError:
            pass


def _run_with_hard_timeout(argv: list[str], prompt: str, timeout: float, env: dict) -> _ProcResult:
    """subprocess.run(timeout=...) 과 같은 인터페이스지만, 시간 초과 시 프로세스 **트리 전체**를 끊는다."""
    try:
        proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, encoding="utf-8", errors="replace", cwd=ROOT, env=env)
    except OSError:
        raise
    try:
        out, err = proc.communicate(input=prompt, timeout=timeout)
        return _ProcResult(proc.returncode, out or "", err or "")
    except subprocess.TimeoutExpired:
        _kill_process_tree(proc.pid)
        try:
            out, err = proc.communicate(timeout=10)       # 트리를 끊었으니 파이프가 곧 닫혀야 한다
        except subprocess.TimeoutExpired:
            out, err = "", "(프로세스 트리는 강제 종료했으나 출력 회수에 실패했다)"
        raise subprocess.TimeoutExpired(argv, timeout, output=out, stderr=err)


def _run_dir_rel(run_dir: Path) -> str | None:
    try:
        return run_dir.resolve().relative_to(ROOT).as_posix() + "/"
    except ValueError:
        return None


def repo_changed_paths(exclude_rel: str | None) -> list[str]:
    """`git status`(무시된 파일 포함)로 바뀐 경로를 본다. exclude_rel 아래는 보지 않는다.

    읽기 전용 호출이 실제로 파일을 건드리지 않았는지 확인하는 보강 장치다. CLI 의 권한 모드가
    비대화형에서 fail-open 일 수 있다는 것이 실제로 관찰됐다(아래 call_ai 의 주석 참고).
    git 을 쓸 수 없으면 조용히 빈 목록을 돌려준다 — 이 검사는 주 방어선이 아니라 보강 장치다.
    """
    try:
        r = subprocess.run(["git", "status", "--porcelain", "--ignored"], cwd=ROOT, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return []
    if r.returncode != 0:
        return []
    out = []
    for line in r.stdout.splitlines():
        if len(line) < 4:
            continue
        path = line[3:].strip().strip('"')
        if path and not (exclude_rel and path.startswith(exclude_rel)):
            out.append(path)
    return out


def call_ai(ctx: Ctx, key: str, prompt: str, *, write: bool, label: str) -> str:
    """AI 를 한 번 호출하고 응답 텍스트를 돌려준다. 로그는 .cowork/runs/ 에 남긴다.

    읽기 전용 호출(write=False)은 호출 전후로 저장소에 변경이 없었는지 직접 확인한다.
    Gemini 의 `--approval-mode plan` 이 비대화형(-p) 호출에서 쓰기를 막지 못하는 경우가
    실제로 관찰됐다(2026-12-12, 할당량 초과로 죽기 전에 write_file 이 먼저 실행됨).
    CLI 의 권한 모드를 신뢰하지 않고 결과로 직접 검증한다.
    """
    ctx.counter += 1
    tag = f"{ctx.counter:02d}_{key}_{label}"
    out_file = ctx.run_dir / f"{tag}.last.txt" if key == "gpt" else None
    argv = build_argv(key, write=write, out_file=out_file)
    mode = "쓰기" if write else "읽기전용"
    print(f"  ▶ {AI_LABEL[key]:<12} {label} ({mode}, 프롬프트 {len(prompt):,}자)")

    if ctx.dry:
        print("      [dry-run] " + " ".join(f'"{a}"' if " " in a else a for a in argv))
        return ""

    ctx.run_dir.mkdir(parents=True, exist_ok=True)
    (ctx.run_dir / f"{tag}.prompt.txt").write_text(prompt, encoding="utf-8")
    exclude = _run_dir_rel(ctx.run_dir)
    # before 는 재시도 전체를 통틀어 한 번만 찍는다. 재시도 사이에 찍으면, 할당량 오류로 죽기
    # 직전에 몰래 쓰인 파일이 "이전 시도의 before"에 이미 포함돼 다음 시도에서는 안 잡힌다.
    before = repo_changed_paths(exclude) if not write else None

    dotenv_defaults = load_env_file(ROOT / ".env")
    env = dict(dotenv_defaults, **os.environ, PYTHONIOENCODING="utf-8", NO_COLOR="1")
    attempt = 0
    waited_total = 0.0
    while True:
        attempt += 1
        try:
            proc = _run_with_hard_timeout(argv, prompt, ctx.timeout, env)
        except subprocess.TimeoutExpired as exc:
            raise StageError(f"{AI_LABEL[key]} {label}: {ctx.timeout}초 안에 끝나지 않아 "
                             f"프로세스 트리를 강제 종료했다") from exc
        except OSError as exc:
            raise StageError(f"{AI_LABEL[key]} 실행 실패: {exc}") from exc

        combined = (proc.stderr or "") + (proc.stdout or "")
        retryable = (proc.returncode != 0 and QUOTA_PATTERN.search(combined)
                    and attempt < MAX_QUOTA_ATTEMPTS and waited_total < MAX_QUOTA_WAIT_TOTAL)
        if not retryable:
            break
        wait = _extract_retry_seconds(combined)
        wait = (wait + QUOTA_WAIT_MARGIN) if wait is not None else DEFAULT_QUOTA_BACKOFF[
            min(attempt - 1, len(DEFAULT_QUOTA_BACKOFF) - 1)]
        wait = max(1.0, min(wait, MAX_QUOTA_WAIT_TOTAL - waited_total))
        print(f"      할당량/레이트리밋 감지 — {wait:.0f}초 대기 후 재시도 ({attempt}/{MAX_QUOTA_ATTEMPTS - 1})")
        time.sleep(wait)
        waited_total += wait

    text = proc.stdout or ""
    if out_file is not None and out_file.exists():
        text = out_file.read_text(encoding="utf-8", errors="replace")
    (ctx.run_dir / f"{tag}.out.txt").write_text(text, encoding="utf-8")
    (ctx.run_dir / f"{tag}.err.txt").write_text(proc.stderr or "", encoding="utf-8")

    if before is not None:
        unexpected = [p for p in repo_changed_paths(exclude) if p not in before]
        if unexpected:
            shown = ", ".join(unexpected[:10]) + (f" 외 {len(unexpected) - 10}건" if len(unexpected) > 10 else "")
            raise StageError(
                f"{AI_LABEL[key]} {label}: 읽기 전용 호출인데 저장소가 바뀌었다(권한 모드가 막지 못함) — {shown}\n"
                f"      파일을 지우지 않았다. 직접 확인 후 정리하세요.")

    if proc.returncode != 0:
        tail = (proc.stderr or text).strip().splitlines()[-6:]
        tried = f" ({attempt}회 시도 후 포기, 대기 {waited_total:.0f}초)" if attempt > 1 else ""
        raise StageError(f"{AI_LABEL[key]} {label}: 종료 코드 {proc.returncode}{tried}\n      " + "\n      ".join(tail))
    return text


# ──────────────────────────────────────────────────────────────────────────────
# JSON · 후보 검증 · 집계 (순수 함수 — tests/ 에서 시험한다)
# ──────────────────────────────────────────────────────────────────────────────


def pick_json(text: str, must_have: str | None = None) -> dict:
    """응답에서 JSON 객체를 찾는다. 코드펜스나 앞뒤 설명이 있어도 된다."""
    dec = json.JSONDecoder()
    for m in re.finditer(r"\{", text):
        try:
            obj, _ = dec.raw_decode(text[m.start():])
        except ValueError:
            continue
        if isinstance(obj, dict) and (must_have is None or must_have in obj):
            return obj
    raise ValueError("응답에서 JSON 객체를 찾지 못했다" + (f" (필수 키: {must_have})" if must_have else ""))


def normalize_slug(raw: str) -> str:
    s = re.sub(r"[^a-z0-9-]+", "-", str(raw).lower()).strip("-")
    s = re.sub(r"-{2,}", "-", s)[:40].strip("-")
    if not SLUG_RE.match(s):
        raise ValueError(f"슬러그를 만들 수 없다: {raw!r}")
    return s


def _int_or_none(v):
    try:
        return int(float(str(v).replace(",", "")))
    except (TypeError, ValueError):
        return None


CAND_REQUIRED = ("slug", "title", "who_pays", "current_spend", "replacement_price_krw",
                 "why_one_tenth", "mvp_2weeks", "validation_signal")


def validate_candidate(raw: dict, ai: str, taken: set) -> dict:
    missing = [k for k in CAND_REQUIRED if k not in raw]
    if missing:
        raise ValueError(f"{AI_LABEL[ai]} 후보에 필수 키가 없다: {', '.join(missing)}")
    spend = raw["current_spend"]
    if not isinstance(spend, dict):
        raise ValueError(f"{AI_LABEL[ai]} 후보의 current_spend 는 객체여야 한다")
    slug = normalize_slug(raw["slug"])
    if slug in taken:
        slug = normalize_slug(f"{slug}-{ai}")
    evidence = str(spend.get("evidence", "")).strip()
    cand = {
        "ai": ai, "slug": slug, "title": str(raw["title"]).strip(),
        "who_pays": str(raw["who_pays"]).strip(),
        "spend_what": str(spend.get("what", "")).strip() or "미확인",
        "spend_low": _int_or_none(spend.get("monthly_krw_low")),
        "spend_high": _int_or_none(spend.get("monthly_krw_high")),
        "spend_evidence": evidence or "미확인",
        "price": _int_or_none(raw["replacement_price_krw"]),
        "why": str(raw["why_one_tenth"]).strip(), "mvp": str(raw["mvp_2weeks"]).strip(),
        "signal": str(raw["validation_signal"]).strip(),
        "legal": [str(x) for x in raw.get("legal_flags", []) if str(x).strip()],
        "unknowns": [str(x) for x in raw.get("unknowns", []) if str(x).strip()],
    }
    cand["evidence_missing"] = cand["spend_evidence"] in ("미확인", "") or cand["spend_high"] is None
    return cand


def normalize_attacks(raw: dict, attacker: str, targets: dict) -> dict:
    """{target_ai: [ {id, reason, severity, basis} ... ]} 로 정리한다. 이유는 대상당 최대 3개."""
    out = {}
    by_slug = {c["slug"]: ai for ai, c in targets.items()}
    for item in raw.get("attacks", []):
        tgt = by_slug.get(str(item.get("target", "")).strip())
        if tgt is None or tgt == attacker:
            continue
        reasons = []
        for r in item.get("reasons", [])[:3]:
            sev = _int_or_none(r.get("severity")) or 3
            reasons.append({"id": f"{attacker}-{tgt}-{len(reasons) + 1}",
                            "reason": str(r.get("reason", "")).strip(),
                            "severity": min(5, max(1, sev)),
                            "basis": str(r.get("basis", "")).strip() or "근거 미제시"})
        if reasons:
            out[tgt] = reasons
    return out


def tally(candidates: dict, attacks: dict, rebuttals: dict, verdicts: dict) -> list:
    """후보별 방어 성공 수와 점수를 계산한다.

    attacks   {공격자: {대상: [reason...]}}
    rebuttals {제안자: {attack_id: {"conceded": bool, "rebuttal": str}}}
    verdicts  {판정자: {대상: {"score": 0~10, "survived": {attack_id: bool}}}}

    공격이 방어됐다는 것은 ① 제안자가 인정하지 않았고 ② 판정자 **전원**이 방어됐다고 본 경우다
    (판정자가 갈리면 방어 실패로 센다. red-team 이므로 보수적으로 본다).
    """
    rows = []
    for tgt, cand in candidates.items():
        atk = [r for attacker, per in attacks.items() if attacker != tgt for r in per.get(tgt, [])]
        jurors = [j for j in candidates if j != tgt]
        conceded_ids = {aid for aid, v in rebuttals.get(tgt, {}).items() if v.get("conceded")}
        survived, lost_critical = 0, 0
        for a in atk:
            votes = [verdicts.get(j, {}).get(tgt, {}).get("survived", {}).get(a["id"]) for j in jurors]
            ok = a["id"] not in conceded_ids and bool(votes) and all(v is True for v in votes)
            if ok:
                survived += 1
            elif a["severity"] >= 5:
                lost_critical += 1
        scores = [verdicts.get(j, {}).get(tgt, {}).get("score") for j in jurors]
        scores = [s for s in scores if isinstance(s, (int, float))]
        total = len(atk)
        need = math.ceil(total * 2 / 3) if total else 1
        rows.append({
            "ai": tgt, "slug": cand["slug"], "title": cand["title"], "attacks": total,
            "survived": survived, "need": need, "lost_critical": lost_critical,
            "mean_score": (sum(scores) / len(scores)) if scores else 0.0,
            "jurors_scored": len(scores), "evidence_missing": cand["evidence_missing"],
            "eligible": total > 0 and survived >= need and lost_critical == 0,
        })
    rows.sort(key=lambda r: (r["eligible"], r["mean_score"], r["survived"]), reverse=True)
    return rows


# ──────────────────────────────────────────────────────────────────────────────
# BOARD · DECISIONS
# ──────────────────────────────────────────────────────────────────────────────


def next_din_id(*texts: str) -> str:
    nums = [int(n) for t in texts for n in re.findall(r"DIN-(\d+)", t)]
    return f"DIN-{(max(nums) + 1 if nums else 1):03d}"


def next_decision_id(text: str) -> str:
    nums = [int(n) for n in re.findall(r"## D-(\d+)", text)]
    return f"D-{(max(nums) + 1 if nums else 1):03d}"


def add_board_row(board: str, section: str, row_cells: list, key: str) -> str:
    """`## <section>` 아래 표에 행을 추가한다. key 가 이미 문서에 있으면 아무것도 하지 않는다.

    자리표시 행(`| — | — | ...`)이 있으면 그것을 대체한다.
    """
    if key in board:
        return board
    lines = board.split("\n")
    start = next((i for i, l in enumerate(lines) if re.match(rf"^##\s+{re.escape(section)}\b", l)), None)
    if start is None:
        raise ValueError(f"BOARD.md 에서 '## {section}' 절을 찾지 못했다")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    table = [i for i in range(start, end) if lines[i].lstrip().startswith("|")]
    if len(table) < 2:
        raise ValueError(f"'## {section}' 절에 표가 없다")
    ncols = lines[table[0]].count("|") - 1
    cells = (row_cells + [""] * ncols)[:ncols]
    row = "| " + " | ".join(cells) + " |"
    placeholder = next((i for i in table[2:] if re.fullmatch(r"\|(\s*—\s*\|)+", lines[i].strip())), None)
    if placeholder is not None:
        lines[placeholder] = row
    else:
        lines.insert(table[-1] + 1, row)
    return "\n".join(lines)


def mentions_slug(text: str, slug: str) -> bool:
    """슬러그가 단어로서 문서에 있는지 본다. 부분 문자열 일치(research 가 'Research' 절에 걸리는 식)를 피한다."""
    return re.search(rf"(?<![A-Za-z0-9-]){re.escape(slug)}(?![A-Za-z0-9-])", text) is not None


BOARD_SECTION = {"gemini": "Research", "gpt": "Proposal & Review", "claude": "Build"}
BOARD_WHO = {"gemini": "Gemini", "gpt": "GPT", "claude": "Claude"}


def ensure_board_entry(slug: str, stage: str, note: str) -> str | None:
    """BOARD.md 어디에도 슬러그가 없으면 stage 에 맞는 구역에 등록한다. 등록한 항목 ID 를 돌려준다.

    이미 있으면(Paused 구역 포함) 아무것도 하지 않고 None 을 돌려준다. 중복 등록과,
    멈춰 둔 항목을 조용히 되살리는 일을 막기 위해서다.
    """
    board = BOARD.read_text(encoding="utf-8")
    if mentions_slug(board, slug):
        return None
    decisions = DECISIONS.read_text(encoding="utf-8") if DECISIONS.exists() else ""
    din = next_din_id(board, decisions)
    out = {"gemini": f"research/{slug}/README.md", "gpt": f"proposals/{slug}/README.md",
           "claude": f"src/{slug}/"}[stage]
    BOARD.write_text(add_board_row(board, BOARD_SECTION[stage], [
        f"**{din}**", f"`{slug}`", BOARD_WHO[stage], dt.date.today().isoformat(), out, note],
        key=f"`{slug}`"), encoding="utf-8")
    return din


def research_verdict(text: str) -> str:
    """판정 체크박스에서 '중단 권장' 이 체크됐는지 본다. stop | ok | unknown"""
    checked = re.findall(r"-\s*\[[xX]\][^\n]*", text)
    if any("중단 권장" in c for c in checked):
        return "stop"
    return "ok" if checked else "unknown"


def scan_secrets(diff_text: str) -> list:
    return [p.pattern for p in SECRET_PATTERNS if p.search(diff_text)]


# ──────────────────────────────────────────────────────────────────────────────
# git
# ──────────────────────────────────────────────────────────────────────────────


def git(*args, check=True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=check)


def commit_and_push(paths: list, message: str) -> bool:
    """지정한 경로만 스테이징해 커밋·푸시한다. 비밀값이 보이면 중단한다."""
    branch = git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if branch != "main":
        print(f"  ✗ 현재 브랜치가 main 이 아니다({branch}). 푸시하지 않는다.", file=sys.stderr)
        return False
    existing = [p for p in paths if (ROOT / p).exists()]
    if not existing:
        print("  변경할 경로가 없다.")
        return True
    git("add", "--", *existing)
    names = git("diff", "--cached", "--name-only").stdout.split()
    if not names:
        print("  커밋할 변경이 없다.")
        return True
    bad = [n for n in names if re.search(r"(^|/)\.env($|\.)", n) and not n.endswith(".example")]
    hits = scan_secrets(git("diff", "--cached").stdout)
    if bad or hits:
        git("reset", "-q", check=False)
        print(f"  ✗ 비밀값 의심으로 중단했다. 파일: {bad or '-'} / 패턴: {hits or '-'}", file=sys.stderr)
        print("    스테이징을 되돌렸다. 직접 확인한 뒤 수동으로 커밋하세요.", file=sys.stderr)
        return False
    git("commit", "-q", "-m", message)
    r = git("push", "origin", "main", check=False)
    if r.returncode != 0:
        print(f"  ✗ 푸시 실패:\n{(r.stderr or r.stdout).strip()}", file=sys.stderr)
        print("    커밋은 로컬에 남아 있다.", file=sys.stderr)
        return False
    print(f"  ✓ 커밋·푸시 완료: {message}")
    return True


# ──────────────────────────────────────────────────────────────────────────────
# 프롬프트
# ──────────────────────────────────────────────────────────────────────────────

PRINCIPLE = """\
[선정 원칙 — AGENTS.md 0-1절]
막연한 상상이 아니라 **이미 돈이 나가고 있는 곳**에서 출발한다.
개인·소상공인·기업이 대행사·외주·인건비·고가 툴에 월 수십만~수백만 원을 이미 쓰는 **반복 업무**를 찾고,
그것을 **현재 지출의 약 1/10 가격 소프트웨어**로 대체할 수 있는 기회만 낸다.
- 현재 지출 금액은 공개된 가격(요금표, 견적, 구인 공고 급여, 툴 가격표)에서 근거를 댄다
- 근거를 못 찾으면 "미확인"이라고 쓴다. **금액을 지어내지 않는다**
- 한국 시장·원화 기준. 1~2주 안에 유료 신호(결제·사전예약)를 볼 수 있는 범위여야 한다
"""

LENS = {
    "gemini": "트렌드·시장 — 수요가 커지고 있고 이미 돈이 쓰이는 곳",
    "gpt": "수익성·구매전환 — 지불 의사가 분명하고 단위 경제학이 서는 곳",
    "claude": "기술·자동화 — 소프트웨어로 실제로 대체할 수 있는 반복 업무",
}

READ_ONLY_NOTE = "파일을 수정하거나 생성하지 않는다. 명령을 실행하지 않는다. 응답은 JSON 객체 하나만 출력한다."


def prompt_propose(key: str, taken_slugs: list) -> str:
    return f"""너는 dinance 저장소의 {AI_LABEL[key]} 이다. 먼저 AGENTS.md 를 읽어라.

{PRINCIPLE}
[역할] 아이디어 후보를 **정확히 1개** 낸다. 관점: {LENS[key]}
이미 있는 슬러그는 피한다: {', '.join(taken_slugs) or '(없음)'}

{READ_ONLY_NOTE}
출력 형식:
{{
  "slug": "소문자-하이픈-2~40자",
  "title": "한 줄 이름",
  "who_pays": "누가 돈을 내는가(구체적 고객군)",
  "current_spend": {{
    "what": "지금 무엇에 돈을 쓰는가(대행사/외주/인건비/툴 이름)",
    "monthly_krw_low": 정수 또는 null,
    "monthly_krw_high": 정수 또는 null,
    "evidence": "공개 출처(URL 또는 문서명)와 확인 시점. 못 찾으면 '미확인'"
  }},
  "replacement_price_krw": 월 가격 정수,
  "why_one_tenth": "왜 1/10 가격에서 단위 경제학이 서고, 소프트웨어가 핵심 가치를 내는가",
  "mvp_2weeks": "2주 안에 만들 수 있는 범위",
  "validation_signal": "2주 뒤 무엇이 몇 건이면 계속하는가(행동 기준)",
  "legal_flags": ["인허가·광고·개인정보 등 확인이 필요한 항목"],
  "unknowns": ["확인하지 못한 것"]
}}"""


def prompt_attack(key: str, others: dict) -> str:
    blocks = "\n\n".join(f"### 후보 slug={c['slug']}\n{json.dumps(_public(c), ensure_ascii=False, indent=2)}"
                         for c in others.values())
    return f"""너는 dinance 저장소의 {AI_LABEL[key]} 이다. AGENTS.md 0-2절(교차 검증)을 읽어라.

너의 역할은 **공격자**다. 아래 다른 AI 의 후보 각각에 대해 "실패할 이유 / 안 팔릴 이유"를
**정확히 3가지**씩 쓴다. 봐주지 않는다. 각 이유에는 심각도(1~5, 5=치명)와 근거를 붙인다.
- 흔한 약점을 나열하지 말고 **이 후보 고유의** 약점을 찾는다
- 현재 지출 근거가 '미확인'이거나 1/10 가격에서 단위 경제학이 안 서면 그것을 공격한다
- 근거 없는 주장은 근거를 "추정" 이라고 표시한다

{blocks}

{READ_ONLY_NOTE}
출력 형식:
{{"attacks": [
  {{"target": "<후보 slug>", "reasons": [
    {{"reason": "...", "severity": 1~5, "basis": "근거 또는 논리"}},
    {{"reason": "...", "severity": 1~5, "basis": "..."}},
    {{"reason": "...", "severity": 1~5, "basis": "..."}}
  ]}}
]}}"""


def prompt_rebut(key: str, mine: dict, attacks_on_me: list) -> str:
    items = "\n".join(f"- id={a['id']} (심각도 {a['severity']}): {a['reason']}\n    근거: {a['basis']}"
                      for a in attacks_on_me)
    return f"""너는 dinance 저장소의 {AI_LABEL[key]} 이다. 아래는 네가 낸 후보와 그에 대한 공격이다.

{json.dumps(_public(mine), ensure_ascii=False, indent=2)}

[공격 목록]
{items}

각 공격에 반박한다. **반박할 수 없으면 conceded 를 true 로 하고 인정한다.**
억지 반박은 판정자가 걸러낸다. 인정한 공격은 방어 실패로 센다.

{READ_ONLY_NOTE}
출력 형식:
{{"rebuttals": [{{"id": "<공격 id>", "conceded": true|false, "rebuttal": "..."}}]}}"""


def prompt_judge(key: str, packs: list) -> str:
    parts = []
    for c, attacks, rebuts in packs:
        lines = []
        for a in attacks:
            r = rebuts.get(a["id"], {})
            lines.append(f"- id={a['id']} 심각도 {a['severity']}: {a['reason']}\n"
                         f"    반박({'인정' if r.get('conceded') else '반박'}): {r.get('rebuttal', '(반박 없음)')}")
        parts.append(f"### 후보 slug={c['slug']}\n{json.dumps(_public(c), ensure_ascii=False, indent=2)}\n"
                     f"[공격과 반박]\n" + "\n".join(lines))
    return f"""너는 dinance 저장소의 {AI_LABEL[key]} 이다. **판정자** 역할이다.

아래 각 후보에 대해, 공격마다 **반박이 충분히 설득력 있는지**(survived) 판정하고,
후보 전체를 0~10 으로 채점한다(10 = 2주 안에 유료 신호가 날 가능성이 매우 높음).
- 반박이 논리나 근거 없이 주장만 반복하면 survived=false
- 현재 지출 근거가 '미확인'인 후보는 높은 점수를 줄 수 없다
- 후보를 낸 AI 가 누구인지 신경 쓰지 않는다

{chr(10).join(parts)}

{READ_ONLY_NOTE}
출력 형식:
{{"verdicts": [
  {{"target": "<후보 slug>", "score": 0~10,
    "attack_results": [{{"id": "<공격 id>", "survived": true|false}}]}}
]}}"""


def _public(c: dict) -> dict:
    return {"slug": c["slug"], "title": c["title"], "who_pays": c["who_pays"],
            "current_spend": {"what": c["spend_what"], "monthly_krw_low": c["spend_low"],
                              "monthly_krw_high": c["spend_high"], "evidence": c["spend_evidence"]},
            "replacement_price_krw": c["price"], "why_one_tenth": c["why"],
            "mvp_2weeks": c["mvp"], "validation_signal": c["signal"],
            "legal_flags": c["legal"], "unknowns": c["unknowns"]}


def prompt_gemini_stage(slug: str, topic: str) -> str:
    return f"""너는 dinance 저장소의 Gemini(Research & Strategy Lead)다.
먼저 GEMINI.md, AGENTS.md, research/TEMPLATE.md 를 읽고 그 규칙을 따른다.

아이템 slug: {slug}
주제: {topic}

할 일
1. research/{slug}/README.md 를 작성한다. research/TEMPLATE.md 의 구조를 따르고 반드시 포함한다:
   - **현재 지불 중인 대체 비용** (누가·무엇에·월 얼마, 출처 URL·확인일) — 못 찾으면 '미확인'
   - **1/10 가격 대체 가능성**
   - 수요 근거(행동 데이터 vs 의견 구분), 경쟁·이미 망한 시도, 적법성
   - **미확인 목록**, **반대 근거**, 판정(체크박스 중 하나만 [x] 로 표시)
2. .cowork/BOARD.md 를 갱신한다. 이 아이템을 Research 표에 올린다(항목 ID 는 기존 최대값 다음 번호).
3. 지출 금액을 추정해서 채우지 않는다. 판정 '진행 권장'은 현재 지출 근거가 확인됐을 때만 낸다.

제약
- 쓰기 범위: research/{slug}/ 와 .cowork/BOARD.md 만
- git 명령을 실행하지 않는다(커밋·푸시는 오케스트레이터가 한다)
- 핸드오프 링크 출력은 생략한다(오케스트레이터가 다음 단계를 실행한다)
- 끝나면 한 줄로 판정만 알려라"""


def prompt_gpt_stage(slug: str) -> str:
    return f"""너는 dinance 저장소의 GPT(Business & Review Lead)다.
먼저 AGENTS.md, proposals/TEMPLATE.md 를 읽고, research/{slug}/README.md 를 읽는다.
**리서치의 '미확인 목록'을 가장 먼저 읽는다.** 거기에 아래 계산을 뒤집을 것이 있다.

할 일
1. proposals/{slug}/README.md — proposals/TEMPLATE.md 구조를 따라 작성한다.
   수익 모델, 가격(현재 지출의 약 1/10 근거), 단위 경제학(계산 과정 포함), 1~2주 MVP 스펙,
   검증 지표(숫자), **Red-team 점검 7항목**, 판정(체크박스 하나만 [x]).
2. marketing/{slug}/README.md — GTM: 첫 10명을 어디서 데려오는지, 채널·비용·카피 초안.
   표시·광고 규제를 지킨다(허위·과장, 미표시 광고, 가짜 후기 금지).
3. 단위 경제학이 음수이거나 Red-team 에 미해결이 남으면 판정을 '중단 권장' 으로 한다.

제약
- 쓰기 범위: proposals/{slug}/ 와 marketing/{slug}/ 만
- git 명령을 실행하지 않는다
- 근거 없는 숫자는 '미확인'. 지어내지 않는다"""


def prompt_claude_stage(slug: str) -> str:
    return f"""너는 dinance 저장소의 Claude Code(Engineering & Automation Lead)다.
CLAUDE.md 와 AGENTS.md 를 읽고, proposals/{slug}/README.md 의 MVP 스펙과 Red-team 항목을 읽는다.

할 일
1. src/{slug}/ 에 MVP 를 구현한다. 스펙에 없는 기능을 추가하지 않는다. 버릴 것을 전제로 단순하게 만든다.
2. tests/{slug}/ 에 테스트를 작성한다(파일명 test_*.py). 돈·수량·시간 계산, 멱등성, dry_run 기본값 True,
   비용 상한, 경계값을 다룬다. 외부 호출은 목(mock)으로 대체한다.
3. 외부에 영향을 주는 경로(결제·발송·게시)는 dry_run=True 가 기본값이다. 비용 발생 경로에 상한 가드를 둔다.
4. `python -m pytest tests/{slug} -q` 를 실행해 통과를 확인하고, 실패하면 고친다.
5. src/{slug}/README.md 에 실행 방법과 필요한 환경변수를 적는다. 키 값은 절대 쓰지 않는다.

제약
- 쓰기 범위: src/{slug}/ 와 tests/{slug}/ 만
- git add/commit/push 를 실행하지 않는다(오케스트레이터가 한다)
- 끝나면 검증한 것과 **검증하지 못한 것**을 짧게 알려라"""


# ──────────────────────────────────────────────────────────────────────────────
# 아이디어 발굴
# ──────────────────────────────────────────────────────────────────────────────


def ideate(ctx: Ctx, push: bool) -> int:
    print("\n== 아이디어 발굴 — 3-AI 교차 검증 (AGENTS.md 0-2절)")
    ensure_clis(STAGES, dry=ctx.dry)
    taken = {p.name for d in ("research", "proposals", "src") for p in (ROOT / d).glob("*") if p.is_dir()}
    cands: dict = {}

    print("\n[1/4] 후보 제안 — 각 AI 가 1개씩")
    for key in STAGES:
        raw = call_ai(ctx, key, prompt_propose(key, sorted(taken)), write=False, label="propose")
        if ctx.dry:
            continue
        cands[key] = validate_candidate(pick_json(raw, "slug"), key, taken | {c["slug"] for c in cands.values()})
        c = cands[key]
        print(f"      → {c['slug']}  {c['title']}" + ("   ⚠ 현재 지출 근거 미확인" if c["evidence_missing"] else ""))
    if ctx.dry:
        print("\n(--dry-run) 이후 단계: 공격(3회) → 반박(3회) → 판정(3회) → 채택·등록. 총 12회 호출.")
        return 0

    print("\n[2/4] 공격 — 각 AI 가 다른 두 후보의 '실패할 이유 3가지'")
    attacks: dict = {}
    for key in STAGES:
        others = {k: c for k, c in cands.items() if k != key}
        raw = call_ai(ctx, key, prompt_attack(key, others), write=False, label="attack")
        attacks[key] = normalize_attacks(pick_json(raw, "attacks"), key, cands)
        for tgt, rs in attacks[key].items():
            print(f"      {AI_LABEL[key]} → {cands[tgt]['slug']}: {len(rs)}건 "
                  f"(최대 심각도 {max(r['severity'] for r in rs)})")

    print("\n[3/4] 반박 — 후보를 낸 AI 가 자기 후보의 공격에 답한다")
    rebuttals: dict = {}
    for key in STAGES:
        on_me = [r for attacker, per in attacks.items() if attacker != key for r in per.get(key, [])]
        if not on_me:
            rebuttals[key] = {}
            continue
        raw = call_ai(ctx, key, prompt_rebut(key, cands[key], on_me), write=False, label="rebut")
        rebuttals[key] = {str(r.get("id")): {"conceded": bool(r.get("conceded")),
                                             "rebuttal": str(r.get("rebuttal", "")).strip()}
                          for r in pick_json(raw, "rebuttals").get("rebuttals", [])}
        print(f"      {AI_LABEL[key]}: 인정 {sum(1 for v in rebuttals[key].values() if v['conceded'])}건 / "
              f"반박 {sum(1 for v in rebuttals[key].values() if not v['conceded'])}건")

    print("\n[4/4] 판정 — 후보를 내지 않은 두 AI 가 방어 성공 여부와 점수")
    verdicts: dict = {}
    slug_to_ai = {c["slug"]: k for k, c in cands.items()}
    for key in STAGES:
        packs = []
        for tgt, c in cands.items():
            if tgt == key:
                continue
            on_t = [r for attacker, per in attacks.items() if attacker != tgt for r in per.get(tgt, [])]
            packs.append((c, on_t, rebuttals.get(tgt, {})))
        raw = call_ai(ctx, key, prompt_judge(key, packs), write=False, label="judge")
        verdicts[key] = {}
        for v in pick_json(raw, "verdicts").get("verdicts", []):
            tgt = slug_to_ai.get(str(v.get("target", "")).strip())
            if tgt is None or tgt == key:
                continue
            verdicts[key][tgt] = {
                "score": _int_or_none(v.get("score")) or 0,
                "survived": {str(r.get("id")): bool(r.get("survived")) for r in v.get("attack_results", [])},
            }

    rows = tally(cands, attacks, rebuttals, verdicts)
    print("\n== 결과")
    print(f"   {'후보':<28}{'방어':>9}{'치명 실패':>10}{'점수':>7}  판정")
    for r in rows:
        mark = "통과" if r["eligible"] else "탈락"
        warn = "  ⚠ 지출 근거 미확인" if r["evidence_missing"] else ""
        print(f"   {r['slug']:<28}{r['survived']:>4}/{r['attacks']:<4}{r['lost_critical']:>10}"
              f"{r['mean_score']:>7.1f}  {mark}{warn}")

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M")
    report = write_ideation_report(stamp, cands, attacks, rebuttals, verdicts, rows)
    winner = next((r for r in rows if r["eligible"]), None)
    if winner is None:
        print("\n채택할 후보가 없다. 반박을 통과한 후보가 없으므로 억지로 고르지 않는다.")
        print(f"전체 기록: {report.relative_to(ROOT)}")
        return EXIT_NO_PICK

    cand = cands[winner["ai"]]
    din_id, d_id = register(cand, winner, report, stamp)
    print(f"\n✓ 채택: {cand['slug']} ({AI_LABEL[winner['ai']]} 제안)  → BOARD {din_id}, DECISIONS {d_id}")
    print(f"  전체 기록: {report.relative_to(ROOT)}")
    print(f"  다음: python scripts/cowork_run.py --slug {cand['slug']} --topic \"{cand['title']}\"")
    if push:
        commit_and_push([".cowork/BOARD.md", ".cowork/DECISIONS.md", f".cowork/ideation/{report.name}"],
                        f"[Cowork] docs: register idea {cand['slug']} via 3-AI red-team")
    return 0


def write_ideation_report(stamp, cands, attacks, rebuttals, verdicts, rows) -> Path:
    IDEATION.mkdir(parents=True, exist_ok=True)
    path = IDEATION / f"{stamp}.md"
    out = [f"# 아이디어 발굴 기록 — {stamp}", "",
           "> 3-AI 교차 검증(`AGENTS.md` 0-2절). 판정자 두 명 중 한 명은 공격자이기도 하다.", ""]
    out += ["## 결과", "", "| 후보 | 제안 | 방어 | 치명 실패 | 평균 점수 | 판정 |", "|---|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {r['slug']} | {AI_LABEL[r['ai']]} | {r['survived']}/{r['attacks']} (필요 {r['need']}) | "
                   f"{r['lost_critical']} | {r['mean_score']:.1f} | {'통과' if r['eligible'] else '탈락'} |")
    for ai, c in cands.items():
        out += ["", f"## 후보: {c['slug']} — {c['title']} ({AI_LABEL[ai]})", "",
                f"- 누가 내는가: {c['who_pays']}",
                f"- 현재 지출: {c['spend_what']} / 월 {_krw(c['spend_low'])} ~ {_krw(c['spend_high'])}",
                f"- 근거: {c['spend_evidence']}",
                f"- 우리 가격: 월 {_krw(c['price'])}",
                f"- 1/10 가능성: {c['why']}",
                f"- MVP(2주): {c['mvp']}", f"- 검증 신호: {c['signal']}",
                f"- 적법성 확인: {', '.join(c['legal']) or '-'}",
                f"- 미확인: {', '.join(c['unknowns']) or '-'}", "", "### 공격과 반박"]
        for attacker, per in attacks.items():
            for a in per.get(ai, []):
                rb = rebuttals.get(ai, {}).get(a["id"], {})
                votes = [f"{AI_LABEL[j]}={'방어' if verdicts.get(j, {}).get(ai, {}).get('survived', {}).get(a['id']) else '실패'}"
                         for j in cands if j != ai]
                out += [f"- **[{AI_LABEL[attacker]} · 심각도 {a['severity']}]** {a['reason']}",
                        f"  - 근거: {a['basis']}",
                        f"  - {'인정' if rb.get('conceded') else '반박'}: {rb.get('rebuttal', '(없음)')}",
                        f"  - 판정: {', '.join(votes)}"]
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return path


def _krw(v) -> str:
    return "미확인" if v is None else f"{v:,}원"


def register(cand: dict, win: dict, report: Path, stamp: str):
    board = BOARD.read_text(encoding="utf-8")
    decisions = DECISIONS.read_text(encoding="utf-8")
    din = next_din_id(board, decisions)
    d_id = next_decision_id(decisions)
    today = dt.date.today().isoformat()
    BOARD.write_text(add_board_row(
        board, "Backlog",
        [f"**{din}**", f"{cand['title']} (`{cand['slug']}`)", AI_LABEL[cand["ai"]], today,
         f"{cand['who_pays']} — 현재 {cand['spend_what']}에 지출 → 월 {_krw(cand['price'])}"],
        key=f"`{cand['slug']}`"), encoding="utf-8")
    entry = f"""

---

## {d_id}: 3-AI 교차 검증으로 `{cand['slug']}` 채택

- 날짜: {today}
- 상태: 확정 (Backlog 등록 — 사용자 승인 전)
- 결정자: Gemini · GPT · Claude (교차 검증)
- 관련 항목: {din}

**맥락** — 아이디어를 한 AI 가 정하지 않기 위해 3개 AI 가 각 1개씩 후보를 내고 서로 공격했다.

**결정** — `{cand['slug']}` ({cand['title']}), {AI_LABEL[cand['ai']]} 제안.

**이유**
- 방어 {win['survived']}/{win['attacks']} (필요 {win['need']}), 치명 공격 방어 실패 {win['lost_critical']}건, 평균 점수 {win['mean_score']:.1f}
- 현재 지출: {cand['spend_what']} / 월 {_krw(cand['spend_low'])} ~ {_krw(cand['spend_high'])} (근거: {cand['spend_evidence']})
- 우리 가격: 월 {_krw(cand['price'])}
{"- ⚠ 현재 지출 근거가 '미확인'이다. 리서치 단계에서 반드시 확인한다" if cand['evidence_missing'] else ""}

**뒤집는 조건** — 리서치에서 현재 지출을 확인하지 못하거나 1/10 가격에서 단위 경제학이 음수이면 중단한다.

**전체 기록** — `.cowork/ideation/{report.name}`
"""
    DECISIONS.write_text(decisions.rstrip("\n") + entry, encoding="utf-8")
    return din, d_id


# ──────────────────────────────────────────────────────────────────────────────
# 파이프라인
# ──────────────────────────────────────────────────────────────────────────────


def find_bash():
    """Windows 의 WSL 런처(System32/WindowsApps)는 제외하고 진짜 bash 를 찾는다."""
    found = shutil.which("bash")
    if found and not re.search(r"(?i)windowsapps|system32", found):
        return found
    for cand in (r"C:\Program Files\Git\bin\bash.exe", r"C:\Program Files (x86)\Git\bin\bash.exe"):
        if Path(cand).exists():
            return cand
    return found if found and sys.platform != "win32" else None


def scaffold(slug: str, dry: bool) -> None:
    if (ROOT / "research" / slug).exists():
        print(f"  스캐폴딩 있음: {slug}")
        return
    bash = find_bash()
    if bash is None:
        raise StageError("bash 를 찾지 못했다. Git for Windows 를 설치하거나 WSL 밖의 bash 를 PATH 에 두세요.")
    print(f"  스캐폴딩 생성: bash scripts/new_project.sh {slug}")
    if dry:
        return
    r = subprocess.run([bash, "scripts/new_project.sh", slug], cwd=ROOT, capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise StageError("new_project.sh 실패:\n" + (r.stderr or r.stdout).strip())


def require_file(rel: str, why: str) -> Path:
    p = ROOT / rel
    if not p.exists() or p.stat().st_size < 200:
        raise StageError(f"{rel} 가 없거나 비어 있다 — {why}")
    return p


def run_pytest(slug: str) -> bool:
    tests = ROOT / "tests" / slug
    if not list(tests.glob("test_*.py")):
        print(f"  ✗ tests/{slug}/ 에 test_*.py 가 없다 — 테스트가 작성되지 않았다.", file=sys.stderr)
        return False
    probe_ = subprocess.run([sys.executable, "-m", "pytest", "--version"], capture_output=True, text=True)
    if probe_.returncode != 0:
        print("  ✗ pytest 가 설치되어 있지 않아 테스트를 확인할 수 없다.  pip install pytest", file=sys.stderr)
        return False
    r = subprocess.run([sys.executable, "-m", "pytest", f"tests/{slug}", "-q"], cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    tail = "\n".join((r.stdout or "").strip().splitlines()[-6:])
    print("  " + tail.replace("\n", "\n  "))
    return r.returncode == 0


def pipeline(ctx: Ctx, slug: str, topic: str | None, start: str, auto: bool, push: bool) -> int:
    order = STAGES[STAGES.index(start):]
    print(f"\n== 파이프라인: {slug}   단계: {' → '.join(AI_LABEL[s] for s in order)}")
    ensure_clis(order, dry=ctx.dry)
    paths = [f"research/{slug}", f"proposals/{slug}", f"marketing/{slug}", f"src/{slug}",
             f"tests/{slug}", ".cowork/BOARD.md"]
    try:
        if start != "gemini" and not ctx.dry:
            # 중간 단계부터 시작하면 Gemini 의 BOARD 등록이 건너뛰어진다. 없으면 시작 단계 구역에 등록한다.
            try:
                din = ensure_board_entry(slug, start, f"--from {start} 로 시작해 자동 등록")
                if din:
                    print(f"  BOARD.md 에 {slug} 가 없어 {BOARD_SECTION[start]} 구역에 {din} 로 등록했다.")
            except (ValueError, OSError) as exc:      # BOARD 구조 문제로 작업 자체를 막지는 않는다
                print(f"  ⚠ BOARD.md 에 자동 등록하지 못했다({exc}). 수동으로 등록하세요.", file=sys.stderr)
        if "gemini" in order:
            print("\n[1/3] Gemini — 리서치")
            scaffold(slug, ctx.dry)
            call_ai(ctx, "gemini", prompt_gemini_stage(slug, topic or slug), write=True, label="research")
            if not ctx.dry:
                text = require_file(f"research/{slug}/README.md", "Gemini 가 리서치 문서를 만들지 못했다").read_text(encoding="utf-8")
                if "현재 지불 중인 대체 비용" not in text:
                    print("  ⚠ README 에 '현재 지불 중인 대체 비용' 절이 없다(AGENTS.md 0-1절).")
                if research_verdict(text) == "stop":
                    print("\n리서치 판정이 '중단 권장' 이다. 파이프라인을 멈춘다.")
                    print(f"  근거: research/{slug}/README.md")
                    return EXIT_STOPPED
                din = ensure_board_entry(slug, "gemini", "리서치 완료")
                if din:
                    print(f"  BOARD.md 에 Gemini 가 항목을 올리지 않아 오케스트레이터가 {din} 로 등록했다.")

        if "gpt" in order:
            print("\n[2/3] GPT(Codex) — 제안서·마케팅")
            if not ctx.dry:
                require_file(f"research/{slug}/README.md", "먼저 Gemini 단계를 실행하세요 (--from gemini)")
            call_ai(ctx, "gpt", prompt_gpt_stage(slug), write=True, label="proposal")
            if not ctx.dry:
                prop = require_file(f"proposals/{slug}/README.md", "GPT 가 제안서를 만들지 못했다")
                require_file(f"marketing/{slug}/README.md", "GPT 가 마케팅 문서를 만들지 못했다")
                if research_verdict(prop.read_text(encoding="utf-8")) == "stop":
                    print("\n제안서 판정이 '중단 권장' 이다(단위 경제학 음수 또는 Red-team 미해결). 구현하지 않는다.")
                    print(f"  근거: proposals/{slug}/README.md")
                    return EXIT_STOPPED

            if not auto and not ctx.dry:
                if not sys.stdin.isatty():
                    answer = "n"
                    print(GATE_QUESTION + "(입력 불가 환경 → N)")
                else:
                    answer = input("\n" + GATE_QUESTION).strip().lower()
                if answer not in ("y", "yes"):
                    print("\n구현 단계를 건너뛰었다. 이어서 실행하려면:")
                    print(f"  python scripts/cowork_run.py --slug {slug} --from claude"
                          + (" --push" if push else ""))
                    return 0

        if "claude" in order:
            print("\n[3/3] Claude Code — MVP 구현·테스트")
            if not ctx.dry:
                require_file(f"proposals/{slug}/README.md", "먼저 GPT 단계를 실행하세요 (--from gpt)")
            call_ai(ctx, "claude", prompt_claude_stage(slug), write=True, label="build")
            if not ctx.dry:
                print("\n  테스트를 직접 실행해 확인한다 (AI 의 보고를 믿지 않는다)")
                if not run_pytest(slug):
                    print("\n테스트가 통과하지 않아 푸시하지 않는다.", file=sys.stderr)
                    return EXIT_TESTS
    except StageError as exc:
        print(f"\n✗ 단계 실패: {exc}", file=sys.stderr)
        print(f"  로그: {ctx.run_dir.relative_to(ROOT)}", file=sys.stderr)
        return EXIT_STAGE

    if ctx.dry:
        print("\n(--dry-run) 실제 호출·파일 변경·푸시는 하지 않았다.")
        return 0
    print(f"\n✓ 파이프라인 완료: {slug}")
    if push:
        ok = commit_and_push(paths, f"[Cowork] feat({slug}): complete 3-AI pipeline")
        return 0 if ok else EXIT_STAGE
    print("  --push 가 없어 커밋하지 않았다. 변경은 작업 트리에 있다.")
    return 0


# ──────────────────────────────────────────────────────────────────────────────
# main
# ──────────────────────────────────────────────────────────────────────────────


def cmd_check() -> int:
    print("AI CLI 점검 (실제 --help 를 읽어 필요한 플래그를 확인한다)\n")
    bad = 0
    for key in STAGES:
        spec, info = CLIS[key], probe(CLIS[key])
        if info["path"] is None:
            print(f"  ✗ {AI_LABEL[key]:<12} 미설치      설치: {spec.install}")
            bad += 1
        elif info["error"] or info["missing"]:
            print(f"  ✗ {AI_LABEL[key]:<12} {info['path']}\n      " + (info["error"] or "없는 플래그: " + ", ".join(info["missing"])))
            bad += 1
        else:
            extra = ""
            if key == "gemini":
                extra = f"   쓰기 플래그: {gemini_write_flags(info['help']) or '못 찾음'}"
            print(f"  ✓ {AI_LABEL[key]:<12} {info['path']}{extra}")
    if probe(CLIS["gemini"])["path"] is None:
        print("\n  참고: Gemini 플래그는 이 PC 에서 미검증이다. 설치 후 이 점검이 실제 --help 로 확인한다.")
    print("\n  이 점검은 설치와 플래그 존재만 본다. 로그인·실제 응답은 확인하지 않는다.")
    return 0 if bad == 0 else EXIT_USAGE


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="cowork_run.py", formatter_class=argparse.RawDescriptionHelpFormatter,
        description="Gemini · GPT(Codex) · Claude Code 3-AI 오케스트레이터",
        epilog="""예시
  아이디어 발굴부터:   python scripts/cowork_run.py --ideate
  특정 아이템 전체:    python scripts/cowork_run.py --slug ai-resume --topic "이력서 첨삭 자동화" --push
  중단된 곳에서 이어서: python scripts/cowork_run.py --slug ai-resume --from claude --auto --push
  CLI 점검:            python scripts/cowork_run.py --check
  호출만 미리 보기:    python scripts/cowork_run.py --slug ai-resume --topic "..." --dry-run

주의
  · 이 스크립트는 3개 AI 를 실제로 호출한다. 호출마다 구독 한도나 API 비용이 든다.
  · --ideate 는 AI 호출 12회, --slug 는 3회다.
  · Windows 에서 python3 가 스토어 스텁이면 python 으로 실행하세요.
  · 종료 코드: 0 성공 / 1 단계 실패 / 2 사용법·환경 / 3 채택 후보 없음 / 4 중단 권장 / 5 테스트 실패""")
    p.add_argument("--ideate", action="store_true", help="주제 없이 3-AI 가 후보를 내고 교차 Red-team 후 1개를 등록")
    p.add_argument("--slug", help="아이템 슬러그(소문자·숫자·하이픈 2~40자). 폴더가 없으면 new_project.sh 를 호출")
    p.add_argument("--topic", help="아이템 설명(처음부터 실행할 때 필수)")
    p.add_argument("--from", dest="start", choices=["gemini", "gpt", "claude"], default="gemini",
                   help="이 단계부터 실행(앞 단계 산출물이 있어야 함)")
    p.add_argument("--auto", action="store_true", help="구현 전 사용자 승인(y/N)을 건너뜀")
    p.add_argument("--push", action="store_true", help="완료 후 git add·commit·push origin main")
    p.add_argument("--check", action="store_true", help="3개 CLI 설치와 플래그만 점검하고 종료")
    p.add_argument("--dry-run", action="store_true", help="실행할 명령만 출력(AI 호출·파일 변경·푸시 없음)")
    p.add_argument("--timeout", type=int, default=1800, help="AI 호출 1회당 제한 시간(초), 기본 1800")
    return p


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass
    args = build_parser().parse_args(argv)

    if args.check:
        return cmd_check()
    if args.ideate == bool(args.slug):
        print("--ideate 와 --slug 중 정확히 하나를 지정해야 한다.  (--help 참조)", file=sys.stderr)
        return EXIT_USAGE
    if args.slug:
        if not SLUG_RE.match(args.slug):
            print(f"슬러그 형식이 올바르지 않다: {args.slug!r} (소문자·숫자·하이픈, 2~40자)", file=sys.stderr)
            return EXIT_USAGE
        if args.start == "gemini" and not args.topic:
            print("처음부터 실행하려면 --topic 이 필요하다.", file=sys.stderr)
            return EXIT_USAGE
    if args.timeout < 30:
        print("--timeout 은 30 이상이어야 한다.", file=sys.stderr)
        return EXIT_USAGE

    run_dir = RUNS / (dt.datetime.now().strftime("%Y%m%d-%H%M%S") + (f"_{args.slug}" if args.slug else "_ideate"))
    ctx = Ctx(dry=args.dry_run, timeout=args.timeout, run_dir=run_dir)
    try:
        if args.ideate:
            return ideate(ctx, args.push)
        return pipeline(ctx, args.slug, args.topic, args.start, args.auto, args.push)
    except StageError as exc:
        print(f"\n✗ {exc}", file=sys.stderr)
        return EXIT_STAGE
    except ValueError as exc:
        print(f"\n✗ AI 응답을 해석하지 못했다: {exc}", file=sys.stderr)
        print(f"  원문은 {run_dir.relative_to(ROOT)} 에 있다.", file=sys.stderr)
        return EXIT_STAGE
    except KeyboardInterrupt:
        print("\n중단했다.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
