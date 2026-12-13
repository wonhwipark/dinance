"""scripts/cowork_run.py 의 순수 함수와 안전 장치 시험. AI 를 호출하지 않는다.

    python -m unittest discover -s tests/cowork_run -v
    python -m pytest tests/cowork_run -q          # pytest 가 있으면
"""
from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "cowork_run.py"
spec = importlib.util.spec_from_file_location("cowork_run", SCRIPT)
cr = importlib.util.module_from_spec(spec)
sys.modules["cowork_run"] = cr          # dataclass + from __future__ annotations 에 필요
spec.loader.exec_module(cr)


def cand(ai, slug, **kw):
    base = {"slug": slug, "title": f"{slug} title", "who_pays": "소상공인",
            "current_spend": {"what": "대행사", "monthly_krw_low": 300000, "monthly_krw_high": 900000,
                              "evidence": "https://example.com/pricing (2026-12)"},
            "replacement_price_krw": 39000, "why_one_tenth": "x", "mvp_2weeks": "y",
            "validation_signal": "결제 3건"}
    base.update(kw)
    return cr.validate_candidate(base, ai, set())


class TestPickJson(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(cr.pick_json('{"a": 1}'), {"a": 1})

    def test_code_fence_and_prose(self):
        text = '설명입니다.\n```json\n{"slug": "x", "n": {"k": [1, 2]}}\n```\n끝'
        self.assertEqual(cr.pick_json(text, "slug")["n"], {"k": [1, 2]})

    def test_skips_object_without_required_key(self):
        text = '{"noise": 1} 그리고 {"attacks": []}'
        self.assertEqual(cr.pick_json(text, "attacks"), {"attacks": []})

    def test_no_json_raises(self):
        with self.assertRaises(ValueError):
            cr.pick_json("JSON 이 없다")

    def test_missing_required_key_raises(self):
        with self.assertRaises(ValueError):
            cr.pick_json('{"a": 1}', "slug")

    def test_truncated_json_raises(self):
        with self.assertRaises(ValueError):
            cr.pick_json('{"slug": "x", "n": ')


class TestLoadEnvFile(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_missing_file_returns_empty(self):
        self.assertEqual(cr.load_env_file(self.tmp / "nope.env"), {})

    def test_parses_pairs_skips_comments_and_blanks(self):
        p = self.tmp / ".env"
        p.write_text("# 주석\nGEMINI_API_KEY=abc123\n\nDRY_RUN=true\n", encoding="utf-8")
        self.assertEqual(cr.load_env_file(p), {"GEMINI_API_KEY": "abc123", "DRY_RUN": "true"})

    def test_strips_matching_quotes(self):
        p = self.tmp / ".env"
        p.write_text('KEY1="quoted"\nKEY2=\'single\'\nKEY3=bare\n', encoding="utf-8")
        self.assertEqual(cr.load_env_file(p), {"KEY1": "quoted", "KEY2": "single", "KEY3": "bare"})

    def test_lines_without_equals_are_skipped(self):
        p = self.tmp / ".env"
        p.write_text("not a kv line\nOK=1\n", encoding="utf-8")
        self.assertEqual(cr.load_env_file(p), {"OK": "1"})

    def test_utf8_bom_does_not_leak_into_first_key(self):
        """2026-12-13: PowerShell `Set-Content -Encoding utf8` 가 BOM을 붙여 썼더니
        첫 키가 "\\ufeffGEMINI_API_KEY" 로 파싱돼 실제 조회(`GEMINI_API_KEY`)에서 못 찾았다."""
        p = self.tmp / ".env"
        p.write_bytes(b"\xef\xbb\xbfGEMINI_API_KEY=abc123\nOTHER=1\n")
        self.assertEqual(cr.load_env_file(p), {"GEMINI_API_KEY": "abc123", "OTHER": "1"})


class TestSlug(unittest.TestCase):
    def test_normalizes(self):
        self.assertEqual(cr.normalize_slug("AI Resume_Review!"), "ai-resume-review")

    def test_truncates_to_40(self):
        self.assertLessEqual(len(cr.normalize_slug("a" * 80)), 40)

    def test_unfixable_raises(self):
        with self.assertRaises(ValueError):
            cr.normalize_slug("!!!")

    def test_regex(self):
        self.assertTrue(cr.SLUG_RE.match("ai-resume"))
        for bad in ("-a", "a-", "A-b", "a_b", "a", "x" * 41):
            self.assertIsNone(cr.SLUG_RE.match(bad), bad)


class TestValidateCandidate(unittest.TestCase):
    def test_ok(self):
        c = cand("gemini", "good-idea")
        self.assertEqual(c["spend_high"], 900000)
        self.assertFalse(c["evidence_missing"])

    def test_missing_key_raises(self):
        with self.assertRaises(ValueError):
            cr.validate_candidate({"slug": "x"}, "gemini", set())

    def test_evidence_missing_is_flagged_not_hidden(self):
        c = cand("gpt", "no-proof", current_spend={"what": "툴", "evidence": ""})
        self.assertTrue(c["evidence_missing"])
        self.assertEqual(c["spend_evidence"], "미확인")

    def test_amount_not_invented(self):
        c = cand("gpt", "no-amount", current_spend={"what": "툴", "evidence": "문서"})
        self.assertIsNone(c["spend_high"])
        self.assertTrue(c["evidence_missing"])

    def test_slug_collision_gets_ai_suffix(self):
        c = cr.validate_candidate({"slug": "dup", "title": "t", "who_pays": "w",
                                   "current_spend": {"what": "w", "evidence": "e"},
                                   "replacement_price_krw": 1, "why_one_tenth": "x",
                                   "mvp_2weeks": "y", "validation_signal": "z"}, "claude", {"dup"})
        self.assertEqual(c["slug"], "dup-claude")

    def test_comma_numbers(self):
        c = cand("gemini", "commas", current_spend={"what": "w", "monthly_krw_high": "1,200,000",
                                                    "evidence": "e"})
        self.assertEqual(c["spend_high"], 1200000)


def attack(attacker, target_ai, severities, cands):
    rs = [{"reason": f"r{i}", "severity": s, "basis": "b"} for i, s in enumerate(severities)]
    return cr.normalize_attacks({"attacks": [{"target": cands[target_ai]["slug"], "reasons": rs}]},
                                attacker, cands)


class TestNormalizeAttacks(unittest.TestCase):
    def setUp(self):
        self.c = {"gemini": cand("gemini", "g-idea"), "gpt": cand("gpt", "p-idea"),
                  "claude": cand("claude", "c-idea")}

    def test_max_three_reasons(self):
        out = attack("gemini", "gpt", [3, 3, 3, 3, 3], self.c)
        self.assertEqual(len(out["gpt"]), 3)

    def test_cannot_attack_own_candidate(self):
        self.assertEqual(attack("gemini", "gemini", [3, 3, 3], self.c), {})

    def test_unknown_target_ignored(self):
        out = cr.normalize_attacks({"attacks": [{"target": "nope", "reasons": [{"reason": "x"}]}]},
                                   "gemini", self.c)
        self.assertEqual(out, {})

    def test_severity_clamped_and_basis_defaulted(self):
        out = cr.normalize_attacks({"attacks": [{"target": "p-idea", "reasons": [
            {"reason": "x", "severity": 99}, {"reason": "y", "severity": -4}]}]}, "gemini", self.c)
        self.assertEqual([r["severity"] for r in out["gpt"]], [5, 1])
        self.assertEqual(out["gpt"][0]["basis"], "근거 미제시")

    def test_attack_ids_unique(self):
        out = attack("gemini", "gpt", [3, 3, 3], self.c)
        ids = [r["id"] for r in out["gpt"]]
        self.assertEqual(len(set(ids)), 3)


def world(survive, conceded=(), scores=(8, 8)):
    """gpt 후보 하나를 두 공격자(gemini, claude)가 3개씩 공격하는 상황을 만든다."""
    c = {"gemini": cand("gemini", "g-idea"), "gpt": cand("gpt", "p-idea"),
         "claude": cand("claude", "c-idea")}
    atk = {"gemini": attack("gemini", "gpt", [3, 3, 5], c), "claude": attack("claude", "gpt", [3, 3, 3], c),
           "gpt": {}}
    ids = [r["id"] for a in ("gemini", "claude") for r in atk[a]["gpt"]]
    rebut = {"gpt": {i: {"conceded": i in conceded, "rebuttal": "r"} for i in ids}}
    verd = {j: {"gpt": {"score": scores[n], "survived": {i: i in survive for i in ids}}}
            for n, j in enumerate(("gemini", "claude"))}
    return c, atk, rebut, verd, ids


class TestTally(unittest.TestCase):
    def row(self, rows, ai="gpt"):
        return next(r for r in rows if r["ai"] == ai)

    def test_all_survive_is_eligible(self):
        c, a, r, v, ids = world(survive=set(world(())[4]))
        row = self.row(cr.tally(c, a, r, v))
        self.assertEqual((row["survived"], row["attacks"]), (6, 6))
        self.assertTrue(row["eligible"])

    def test_threshold_is_two_thirds(self):
        ids = world(())[4]
        for k, expected in ((4, True), (3, False)):
            c, a, r, v, _ = world(survive=set(ids[:k]) | {ids[2]} if k == 4 else set(ids[:3]))
            row = self.row(cr.tally(c, a, r, v))
            self.assertEqual(row["need"], 4)

    def test_critical_failure_disqualifies_even_with_high_survival(self):
        c, a, r, v, ids = world(survive=set(world(())[4]))
        critical = next(x["id"] for x in a["gemini"]["gpt"] if x["severity"] == 5)
        for j in v:                                   # 치명 공격만 방어 실패
            v[j]["gpt"]["survived"][critical] = False
        row = self.row(cr.tally(c, a, r, v))
        self.assertEqual(row["survived"], 5)
        self.assertEqual(row["lost_critical"], 1)
        self.assertFalse(row["eligible"])

    def test_concession_overrides_juror_approval(self):
        c, a, r, v, ids = world(survive=set(world(())[4]), conceded=set(world(())[4][:1]))
        row = self.row(cr.tally(c, a, r, v))
        self.assertEqual(row["survived"], 5)

    def test_split_jurors_count_as_failed(self):
        c, a, r, v, ids = world(survive=set(world(())[4]))
        v["claude"]["gpt"]["survived"][ids[0]] = False      # 한 명만 실패 → 보수적으로 실패
        self.assertEqual(self.row(cr.tally(c, a, r, v))["survived"], 5)

    def test_missing_verdict_is_not_survival(self):
        c, a, r, v, ids = world(survive=set(world(())[4]))
        v.pop("gemini")
        row = self.row(cr.tally(c, a, r, v))
        self.assertEqual(row["survived"], 0)
        self.assertFalse(row["eligible"])

    def test_no_attacks_is_not_eligible(self):
        c = {"gemini": cand("gemini", "g-idea"), "gpt": cand("gpt", "p-idea")}
        row = self.row(cr.tally(c, {"gemini": {}, "gpt": {}}, {}, {}))
        self.assertFalse(row["eligible"])

    def test_eligible_ranked_first_then_score(self):
        c, a, r, v, ids = world(survive=set(world(())[4]), scores=(9, 9))
        rows = cr.tally(c, a, r, v)
        self.assertEqual(rows[0]["ai"], "gpt")
        self.assertTrue(rows[0]["eligible"])


BOARD = """# BOARD

## Backlog

| ID | 아이템 | 제안자 | 등록일 | 한 줄 설명 |
|---|---|---|---|---|
| — | — | — | — | — |

---

## Research — Gemini

| ID | 아이템 | 담당 | 시작일 | 산출물 | 상태 |
|---|---|---|---|---|---|
| **DIN-001** | 체계 | Claude | 2026-12-10 | 저장소 | 완료 |

---

## Proposal & Review — GPT

| ID | 아이템 | 담당 | 시작일 | 산출물 | 상태 |
|---|---|---|---|---|---|
| — | — | — | — | — | — |

---

## Build — Claude Code

| ID | 아이템 | 담당 | 시작일 | 산출물 | 상태 |
|---|---|---|---|---|---|
| — | — | — | — | — | — |

---

## Paused

| ID | 아이템 | 상태 |
|---|---|---|
| **DIN-009** | `paused-one` | Paused (Red-team Blocked) |
"""


class TestBoard(unittest.TestCase):
    def test_placeholder_replaced(self):
        out = cr.add_board_row(BOARD, "Backlog", ["**DIN-002**", "`idea`", "GPT", "2026-12-11", "설명"],
                               key="`idea`")
        self.assertIn("| **DIN-002** | `idea` |", out)
        backlog = out.split("## Research")[0]                      # 이 구역의 자리표시만 사라져야 한다
        self.assertNotIn("| — | — | — | — | — |", backlog)
        self.assertIn("| — | — | — | — | — | — |", out.split("## Proposal")[1])   # 다른 구역은 그대로

    def test_append_when_no_placeholder(self):
        out = cr.add_board_row(BOARD, "Research", ["**DIN-002**", "`x`", "Gemini", "d", "p", "s"], key="`x`")
        research = out.split("## Research")[1].split("## Proposal")[0]
        rows = [l for l in research.splitlines() if l.startswith("| **DIN-00")]
        self.assertEqual(len(rows), 2)                              # 기존 DIN-001 + 새 행
        self.assertIn("`x`", rows[1])                               # 표 끝에 추가

    def test_idempotent(self):
        once = cr.add_board_row(BOARD, "Backlog", ["a", "`idea`", "b", "c", "d"], key="`idea`")
        twice = cr.add_board_row(once, "Backlog", ["a", "`idea`", "b", "c", "d"], key="`idea`")
        self.assertEqual(once, twice)

    def test_other_sections_untouched(self):
        out = cr.add_board_row(BOARD, "Backlog", ["a", "`idea`", "b", "c", "d"], key="`idea`")
        self.assertIn("| **DIN-001** | 체계 | Claude |", out)

    def test_missing_section_raises(self):
        with self.assertRaises(ValueError):
            cr.add_board_row(BOARD, "Nope", ["a"], key="`zz-unique-key`")

    def test_mentions_slug_uses_word_boundaries(self):
        self.assertFalse(cr.mentions_slug(BOARD, "research"))     # 'Research' 절 제목과 대소문자·경계 구분
        self.assertFalse(cr.mentions_slug("| ai-resume-pro |", "ai-resume"))   # 더 긴 슬러그의 일부
        self.assertTrue(cr.mentions_slug("| `ai-resume` |", "ai-resume"))
        self.assertTrue(cr.mentions_slug("research/ai-resume/README.md", "ai-resume"))

    def test_next_ids(self):
        self.assertEqual(cr.next_din_id("DIN-001 DIN-007", "DIN-003"), "DIN-008")
        self.assertEqual(cr.next_din_id(""), "DIN-001")
        self.assertEqual(cr.next_decision_id("## D-001: a\n## D-004: b"), "D-005")


class TestVerdict(unittest.TestCase):
    def test_stop_checked(self):
        self.assertEqual(cr.research_verdict("- [ ] 진행 권장\n- [x] **중단 권장** — 이유"), "stop")

    def test_ok_checked(self):
        self.assertEqual(cr.research_verdict("- [x] 진행 권장\n- [ ] 중단 권장 — 이유:"), "ok")

    def test_unchecked_only_is_unknown(self):
        self.assertEqual(cr.research_verdict("- [ ] 진행 권장\n- [ ] 중단 권장"), "unknown")

    def test_uppercase_x(self):
        self.assertEqual(cr.research_verdict("- [X] 중단 권장"), "stop")


class TestSafety(unittest.TestCase):
    def test_secret_scan_detects(self):
        for s in ("key=sk-" + "a" * 30, "ghp_" + "b" * 30, "AIza" + "c" * 35,
                  "-----BEGIN RSA " + "PRIVATE KEY-----", "AKIA" + "D" * 16):
            self.assertTrue(cr.scan_secrets(s), s)

    def test_secret_scan_clean(self):
        self.assertEqual(cr.scan_secrets("그냥 문서 sk-short 와 AKIA 짧음"), [])

    def test_read_mode_cannot_write(self):
        """읽기 모드 명령에는 쓰기 권한이 들어가지 않아야 한다."""
        claude = cr.build_argv("claude", write=False)
        self.assertIn("dontAsk", claude)
        denied = claude[claude.index("--disallowedTools") + 1].split(",")
        for tool in ("Write", "Edit", "Bash"):
            self.assertIn(tool, denied)
        allowed = claude[claude.index("--allowedTools") + 1]
        self.assertNotIn("Write", allowed)
        codex = cr.build_argv("gpt", write=False)
        self.assertEqual(codex[codex.index("-s") + 1], "read-only")

    def test_write_mode_forbids_git_mutation(self):
        claude = cr.build_argv("claude", write=True)
        denied = claude[claude.index("--disallowedTools") + 1]
        for g in ("git push", "git commit", "git add"):
            self.assertIn(g, denied)
        codex = cr.build_argv("gpt", write=True)
        self.assertEqual(codex[codex.index("-s") + 1], "workspace-write")
        self.assertNotIn("danger-full-access", codex)

    def with_gemini_help(self, text):
        saved = dict(cr._probe_cache)
        cr._probe_cache["gemini"] = {"path": "gemini", "missing": [], "help": text, "error": None}
        self.addCleanup(lambda: (cr._probe_cache.clear(), cr._probe_cache.update(saved)))

    def test_gemini_read_uses_plan_mode_and_trusts_folder(self):
        self.with_gemini_help('--approval-mode choices: "default", "auto_edit", "yolo", "plan"  --skip-trust')
        argv = cr.build_argv("gemini", write=False)
        self.assertEqual(argv[argv.index("--approval-mode") + 1], "plan")
        self.assertIn("--skip-trust", argv)
        self.assertNotIn("auto_edit", argv)
        self.assertNotIn("--yolo", argv)

    def test_gemini_write_uses_auto_edit_not_yolo(self):
        self.with_gemini_help('--approval-mode "auto_edit" "yolo" "plan" --yolo --skip-trust')
        argv = cr.build_argv("gemini", write=True)
        self.assertEqual(argv[argv.index("--approval-mode") + 1], "auto_edit")
        self.assertNotIn("--yolo", argv)

    def test_gemini_flags_only_when_help_lists_them(self):
        self.with_gemini_help("--prompt only")
        self.assertEqual(cr.build_argv("gemini", write=False)[1:], ["-p", "Follow the instructions given on stdin."])

    def test_gemini_write_without_known_flag_raises(self):
        self.with_gemini_help("--prompt only")
        with self.assertRaises(cr.StageError):
            cr.build_argv("gemini", write=True)

    def test_prompts_go_through_stdin_not_argv(self):
        for key in ("claude", "gpt"):
            argv = cr.build_argv(key, write=False)
            self.assertTrue(all(len(a) < 400 for a in argv), key)

    def test_stage_prompts_forbid_git_and_limit_scope(self):
        self.assertIn("git", cr.prompt_gemini_stage("x-y", "t"))
        for p in (cr.prompt_gemini_stage("x-y", "t"), cr.prompt_gpt_stage("x-y"),
                  cr.prompt_claude_stage("x-y")):
            self.assertIn("x-y", p)
            self.assertIn("쓰기 범위", p)

    def test_research_prompt_forbids_inventing_spend(self):
        p = cr.prompt_gemini_stage("x-y", "t")
        self.assertIn("추정해서 채우지 않는다", p)
        self.assertIn("현재 지불 중인 대체 비용", p)

    def test_principle_in_ideation_prompt(self):
        p = cr.prompt_propose("gemini", [])
        self.assertIn("1/10", p)
        self.assertIn("지어내지 않는다", p)


class TestRepoChangedPaths(unittest.TestCase):
    """읽기 전용 호출의 보강 장치. Gemini 의 plan 모드가 비대화형에서 쓰기를 막지 못하는 것이
    2026-12-12 에 실제로 관찰됐다(할당량 초과로 죽기 전에 write_file 이 먼저 성공). CLI 의 권한
    모드를 신뢰하지 않고 git status 로 직접 확인한다."""

    def fake_run(self, lines):
        return lambda argv, **kw: type("R", (), {"returncode": 0, "stdout": "\n".join(lines), "stderr": ""})()

    def test_detects_new_ignored_file(self):
        """실제로 관찰된 경우: 읽기 전용 호출인데 .gitignore 에 있는 경로에 파일이 생긴다."""
        saved = cr.subprocess.run
        cr.subprocess.run = self.fake_run(["!! .cowork/runs/other/x.txt", "!! .cowork/runs/_smoke/hello.txt"])
        try:
            self.assertEqual(cr.repo_changed_paths(".cowork/runs/other/"),
                             [".cowork/runs/_smoke/hello.txt"])
        finally:
            cr.subprocess.run = saved

    def test_excludes_own_run_dir(self):
        saved = cr.subprocess.run
        cr.subprocess.run = self.fake_run(["?? .cowork/runs/20261212-abc/out.txt", "M  README.md"])
        try:
            self.assertEqual(cr.repo_changed_paths(".cowork/runs/20261212-abc/"), ["README.md"])
        finally:
            cr.subprocess.run = saved

    def test_quoted_path_unquoted(self):
        saved = cr.subprocess.run
        cr.subprocess.run = self.fake_run(['?? "weird name.txt"'])
        try:
            self.assertEqual(cr.repo_changed_paths(None), ["weird name.txt"])
        finally:
            cr.subprocess.run = saved

    def test_git_unavailable_returns_empty_not_raises(self):
        saved = cr.subprocess.run
        def boom(*a, **k):
            raise OSError("git not found")
        cr.subprocess.run = boom
        try:
            self.assertEqual(cr.repo_changed_paths(None), [])
        finally:
            cr.subprocess.run = saved

    def test_nonzero_exit_treated_as_no_info(self):
        saved = cr.subprocess.run
        cr.subprocess.run = lambda argv, **kw: type("R", (), {"returncode": 128, "stdout": "!! x.txt", "stderr": ""})()
        try:
            self.assertEqual(cr.repo_changed_paths(None), [])
        finally:
            cr.subprocess.run = saved


class TestHardTimeout(unittest.TestCase):
    """프로세스 트리 강제 종료. Windows 에서 gemini.CMD -> node -> node 처럼 여러 겹인 CLI 가
    타임아웃나면, 손자 프로세스가 같은 출력 파이프를 붙든 채 살아남아 부모의 읽기 대기가
    끝나지 않는 것이 2026-12-12~13 에 실제로 관찰됐다(1~3시간 멈춤). 실제 OS 프로세스로도
    확인했다(별도 스모크 테스트, 부모+손자 모두 taskkill /T 로 종료됨)."""

    def test_normal_call_returns_without_touching_kill(self):
        killed = []
        saved = cr._kill_process_tree
        cr._kill_process_tree = lambda pid: killed.append(pid)
        try:
            r = cr._run_with_hard_timeout([sys.executable, "-I", "-c", "print('hi')"], "", 10, {})
        finally:
            cr._kill_process_tree = saved
        self.assertEqual(r.returncode, 0)
        self.assertIn("hi", r.stdout)
        self.assertEqual(killed, [])

    def test_timeout_triggers_tree_kill_not_just_proc_kill(self):
        """시간을 넘기면 proc.kill() 이 아니라 _kill_process_tree 가 불려야 한다(손자까지 잡으려면)."""
        killed = []
        saved = cr._kill_process_tree
        cr._kill_process_tree = lambda pid: killed.append(pid)
        try:
            with self.assertRaises(subprocess.TimeoutExpired):
                cr._run_with_hard_timeout([sys.executable, "-I", "-c", "import time; time.sleep(30)"],
                                          "", 0.3, {})
        finally:
            cr._kill_process_tree = saved
        self.assertEqual(len(killed), 1)

    def test_partial_output_before_timeout_is_preserved(self):
        saved = cr._kill_process_tree
        cr._kill_process_tree = lambda pid: None       # 가짜로 둔다. 실제 종료는 안 하지만 self-exiting 스크립트라 안전
        code = "import time,sys; print('partial', flush=True); time.sleep(0.5)"
        try:
            with self.assertRaises(subprocess.TimeoutExpired) as c:
                cr._run_with_hard_timeout([sys.executable, "-I", "-c", code], "", 0.1, {})
        finally:
            cr._kill_process_tree = saved
        self.assertIn("partial", c.exception.output or "")

    def test_real_grandchild_process_tree_is_fully_killed(self):
        """실제 OS 프로세스 시험. API 호출 없음. 부모가 손자를 띄우고 같은 stdout 을 물려주는
        구조(gemini.CMD -> node -> node 를 흉내)에서, 타임아웃 후 부모+손자가 모두 사라지는지 본다."""
        tmp = Path(tempfile.mkdtemp())
        leaf = tmp / "leaf.py"
        leaf.write_text("import time\nprint('grandchild alive', flush=True)\ntime.sleep(60)\n",
                        encoding="utf-8")
        parent = tmp / "parent.py"
        parent.write_text(
            "import subprocess, sys, time\n"
            f"p = subprocess.Popen([sys.executable, '-I', {str(leaf)!r}], stdout=sys.stdout, stderr=sys.stderr)\n"
            "print('parent alive', p.pid, flush=True)\n"
            "time.sleep(60)\n", encoding="utf-8")
        try:
            with self.assertRaises(subprocess.TimeoutExpired) as c:
                cr._run_with_hard_timeout([sys.executable, "-I", str(parent)], "", 2.0, {})
            self.assertIn("parent alive", c.exception.output or "")
            self.assertIn("grandchild alive", c.exception.output or "")
            time.sleep(1.5)                     # taskkill 이 끝날 시간을 준다
            # Name='python.exe' 로 좁힌다. 안 좁히면 이 확인 명령 자신의 powershell.exe 가
            # -Command 문자열 안에 tmp.name 을 그대로 담고 있어 스스로를 잡아버린다.
            left = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "@(Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object "
                 f"{{$_.CommandLine -like '*{tmp.name}*'}}).Count"],   # @() 로 배열 강제: 0건이면 빈 줄 대신 '0'
                capture_output=True, text=True, timeout=20).stdout.strip()
            self.assertEqual(left, "0", "손자 또는 부모 프로세스가 남아 있다")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestQuotaRetrySeconds(unittest.TestCase):
    def test_retry_in_seconds(self):
        self.assertEqual(cr._extract_retry_seconds("Please retry in 38.589854156s."), 38.589854156)

    def test_retry_after_seconds(self):
        self.assertEqual(cr._extract_retry_seconds("Suggested retry after 38s."), 38.0)

    def test_no_match_returns_none(self):
        self.assertIsNone(cr._extract_retry_seconds("아무 관련 없는 오류"))

    def test_quota_pattern_matches_observed_messages(self):
        for msg in ("status: 429", "RetryableQuotaError: ...", "Quota exceeded for metric",
                    "rate limit exceeded", "rate-limit", "Too Many Requests"):
            self.assertTrue(cr.QUOTA_PATTERN.search(msg), msg)

    def test_quota_pattern_does_not_match_generic_error(self):
        for msg in ("permission denied", "network unreachable", "file not found"):
            self.assertFalse(cr.QUOTA_PATTERN.search(msg), msg)


class TestCallAiQuotaRetry(unittest.TestCase):
    """할당량 자동 대기. 재시도 중에는 실제로 잠들지 않도록 time.sleep 을 가짜로 바꾼다.

    call_ai 의 실제 프로세스 호출은 _run_with_hard_timeout 하나를 거친다(프로세스 트리 강제
    종료가 필요해 subprocess.run 직접 호출에서 바꿨다). 그래서 AI 호출은 _run_with_hard_timeout 을,
    repo_changed_paths 가 쓰는 git status 호출은 그대로 subprocess.run 을 가짜로 바꾼다.
    """

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.saved_root = cr.ROOT
        cr.ROOT = self.tmp
        self.saved_build_argv = cr.build_argv
        cr.build_argv = lambda key, write=False, out_file=None: ["dummy"]
        self.saved_sleep = cr.time.sleep
        self.sleeps = []
        cr.time.sleep = lambda s: self.sleeps.append(s)
        self.saved_hard_timeout = cr._run_with_hard_timeout
        self.saved_subprocess_run = cr.subprocess.run
        cr.subprocess.run = lambda argv, **kw: type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    def tearDown(self):
        cr.ROOT = self.saved_root
        cr.build_argv = self.saved_build_argv
        cr.time.sleep = self.saved_sleep
        cr._run_with_hard_timeout = self.saved_hard_timeout
        cr.subprocess.run = self.saved_subprocess_run

    def ctx(self):
        return cr.Ctx(dry=False, timeout=30, run_dir=self.tmp / ".cowork" / "runs" / "r1")

    def fake_ai(self, results):
        """results: 순서대로 돌려줄 (returncode, stdout, stderr) 목록. 마지막 값을 그 뒤로도 반복한다."""
        calls = {"n": 0}

        def fake(argv, prompt, timeout, env):
            rc, out, err = results[min(calls["n"], len(results) - 1)]
            calls["n"] += 1
            return cr._ProcResult(rc, out, err)
        cr._run_with_hard_timeout = fake
        return calls

    def set_git_lines(self, lines):
        cr.subprocess.run = lambda argv, **kw: type(
            "R", (), {"returncode": 0, "stdout": "\n".join(lines), "stderr": ""})()

    def test_retries_on_429_then_succeeds(self):
        self.fake_ai([(1, "", "status: 429, retry in 5s"), (0, "DONE", "")])
        result = cr.call_ai(self.ctx(), "gemini", "hi", write=False, label="t")
        self.assertEqual(result, "DONE")
        self.assertEqual(self.sleeps, [5.0 + cr.QUOTA_WAIT_MARGIN])

    def test_uses_default_backoff_when_no_seconds_in_message(self):
        self.fake_ai([(1, "", "429 rate limit"), (0, "DONE", "")])
        cr.call_ai(self.ctx(), "gemini", "hi", write=False, label="t")
        self.assertEqual(self.sleeps, [cr.DEFAULT_QUOTA_BACKOFF[0]])

    def test_non_quota_error_does_not_retry(self):
        calls = self.fake_ai([(1, "", "permission denied"), (0, "DONE", "")])
        with self.assertRaises(cr.StageError):
            cr.call_ai(self.ctx(), "gemini", "hi", write=False, label="t")
        self.assertEqual(self.sleeps, [])
        self.assertEqual(calls["n"], 1)

    def test_gives_up_after_max_attempts(self):
        calls = self.fake_ai([(1, "", "429 rate limit")])      # 항상 실패
        with self.assertRaises(cr.StageError) as c:
            cr.call_ai(self.ctx(), "gemini", "hi", write=False, label="t")
        self.assertEqual(calls["n"], cr.MAX_QUOTA_ATTEMPTS)
        self.assertEqual(len(self.sleeps), cr.MAX_QUOTA_ATTEMPTS - 1)
        self.assertIn("시도 후 포기", str(c.exception))

    def test_leaked_write_on_first_attempt_is_still_caught_after_retry_succeeds(self):
        """before 가 재시도 전체를 통틀어 한 번만 찍히는지 확인한다. 1차 시도(할당량 실패 전)에서
        몰래 파일이 생기고 2차 시도가 성공해도, 전체로 보면 읽기 전용 호출이 저장소를 바꾼 것이다."""
        n = {"i": 0}

        def fake(argv, prompt, timeout, env):
            n["i"] += 1
            return (cr._ProcResult(1, "", "429 rate limit") if n["i"] == 1
                    else cr._ProcResult(0, "DONE", ""))
        cr._run_with_hard_timeout = fake

        def git_fake(argv, **kw):
            # 1차 시도 전에는 없고, 1차 시도(할당량으로 실패) 중 몰래 생겼다고 가정
            lines = [] if n["i"] <= 1 else ["!! leaked.txt"]
            return type("R", (), {"returncode": 0, "stdout": "\n".join(lines), "stderr": ""})()
        cr.subprocess.run = git_fake

        with self.assertRaises(cr.StageError) as c:
            cr.call_ai(self.ctx(), "gemini", "hi", write=False, label="t")
        self.assertIn("leaked.txt", str(c.exception))

    def test_write_mode_also_retries_on_quota(self):
        calls = self.fake_ai([(1, "", "429"), (0, "DONE", "")])
        result = cr.call_ai(self.ctx(), "gemini", "hi", write=True, label="t")
        self.assertEqual(result, "DONE")
        self.assertEqual(calls["n"], 2)

    def test_wait_capped_by_total_budget(self):
        huge = cr.MAX_QUOTA_WAIT_TOTAL + 9999
        self.fake_ai([(1, "", f"429 retry in {huge}s"), (0, "DONE", "")])
        cr.call_ai(self.ctx(), "gemini", "hi", write=False, label="t")
        self.assertLessEqual(self.sleeps[0], cr.MAX_QUOTA_WAIT_TOTAL)

    def test_dotenv_fills_subprocess_env_when_os_environ_lacks_key(self):
        """2026-12-13 Gemini 멈춤 진단: GEMINI_API_KEY 가 Windows 사용자 환경변수로만 등록돼
        있어 이 프로세스의 os.environ 에는 없었다 — .env 가 그 기본값을 채워야 한다."""
        (self.tmp / ".env").write_text("GEMINI_API_KEY=from-dotenv\n", encoding="utf-8")
        seen_env = {}

        def fake(argv, prompt, timeout, env):
            seen_env.update(env)
            return cr._ProcResult(0, "DONE", "")
        cr._run_with_hard_timeout = fake

        key_was_set = "GEMINI_API_KEY" in cr.os.environ
        saved = cr.os.environ.pop("GEMINI_API_KEY", None)
        try:
            cr.call_ai(self.ctx(), "gemini", "hi", write=False, label="t")
            self.assertEqual(seen_env.get("GEMINI_API_KEY"), "from-dotenv")
        finally:
            if key_was_set:
                cr.os.environ["GEMINI_API_KEY"] = saved

    def test_real_os_environ_overrides_dotenv_default(self):
        (self.tmp / ".env").write_text("GEMINI_API_KEY=from-dotenv\n", encoding="utf-8")
        seen_env = {}

        def fake(argv, prompt, timeout, env):
            seen_env.update(env)
            return cr._ProcResult(0, "DONE", "")
        cr._run_with_hard_timeout = fake

        saved = cr.os.environ.get("GEMINI_API_KEY")
        cr.os.environ["GEMINI_API_KEY"] = "from-real-env"
        try:
            cr.call_ai(self.ctx(), "gemini", "hi", write=False, label="t")
            self.assertEqual(seen_env.get("GEMINI_API_KEY"), "from-real-env")
        finally:
            if saved is None:
                del cr.os.environ["GEMINI_API_KEY"]
            else:
                cr.os.environ["GEMINI_API_KEY"] = saved


class TestCallAiIntegrity(unittest.TestCase):
    """call_ai 가 읽기 전용 호출 전후로 저장소 변경을 실제로 잡아내는지, 그리고 쓰기 호출에서는
    검사를 건너뛰는지(의도된 변경이므로) 확인한다. 실제 CLI 를 부르지 않는다.

    AI 호출은 _run_with_hard_timeout 을, repo_changed_paths 의 git status 호출은
    subprocess.run 을 가짜로 바꾼다(TestCallAiQuotaRetry 와 같은 이유)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.saved_root, cr.ROOT = cr.ROOT, self.tmp
        self.saved_build_argv = cr.build_argv
        cr.build_argv = lambda key, write=False, out_file=None: ["dummy"]
        self.saved_hard_timeout = cr._run_with_hard_timeout
        self.saved_subprocess_run = cr.subprocess.run

    def tearDown(self):
        cr.ROOT = self.saved_root
        cr.build_argv = self.saved_build_argv
        cr._run_with_hard_timeout = self.saved_hard_timeout
        cr.subprocess.run = self.saved_subprocess_run

    def run_with(self, status_lines, returncode=0, stdout="DONE", write=False):
        cr._run_with_hard_timeout = lambda argv, prompt, timeout, env: cr._ProcResult(returncode, stdout, "")
        cr.subprocess.run = lambda argv, **kw: type(
            "R", (), {"returncode": 0, "stdout": "\n".join(status_lines), "stderr": ""})()
        ctx = cr.Ctx(dry=False, timeout=30, run_dir=self.tmp / ".cowork" / "runs" / "r1")
        return cr.call_ai(ctx, "gemini", "hi", write=write, label="t")

    def test_unexpected_change_on_read_only_raises_even_if_exit_0(self):
        """가장 중요한 경우: CLI 가 성공(0)을 보고해도 몰래 파일을 썼으면 잡아야 한다."""
        calls = {"n": 0}
        cr._run_with_hard_timeout = lambda argv, prompt, timeout, env: cr._ProcResult(0, "DONE", "")

        def git_fake(argv, **kw):
            calls["n"] += 1
            lines = [] if calls["n"] == 1 else ["!! sneaky.txt"]
            return type("R", (), {"returncode": 0, "stdout": "\n".join(lines), "stderr": ""})()
        cr.subprocess.run = git_fake

        ctx = cr.Ctx(dry=False, timeout=30, run_dir=self.tmp / ".cowork" / "runs" / "r1")
        with self.assertRaises(cr.StageError) as c:
            cr.call_ai(ctx, "gemini", "hi", write=False, label="t")
        self.assertIn("sneaky.txt", str(c.exception))
        self.assertIn("저장소가 바뀌었다", str(c.exception))

    def test_no_change_on_read_only_passes(self):
        self.assertEqual(self.run_with([]), "DONE")

    def test_own_run_dir_changes_do_not_trigger(self):
        """오케스트레이터 자신의 로그 기록(run_dir 안)은 위반이 아니다."""
        self.assertEqual(self.run_with(["?? .cowork/runs/r1/01_gemini_t.out.txt"]), "DONE")

    def test_write_mode_skips_the_check_entirely(self):
        """쓰기 단계는 변경이 당연하므로 git status 를 비교하지 않는다(호출 자체를 건너뜀)."""
        calls = {"n": 0}
        cr._run_with_hard_timeout = lambda argv, prompt, timeout, env: cr._ProcResult(0, "DONE", "")

        def git_fake(argv, **kw):
            calls["n"] += 1
            return type("R", (), {"returncode": 0, "stdout": "!! new.txt", "stderr": ""})()
        cr.subprocess.run = git_fake

        ctx = cr.Ctx(dry=False, timeout=30, run_dir=self.tmp / ".cowork" / "runs" / "r1")
        result = cr.call_ai(ctx, "gemini", "hi", write=True, label="t")
        self.assertEqual(result, "DONE")
        self.assertEqual(calls["n"], 0)        # git status 자체를 부르지 않았다

    def test_integrity_violation_takes_priority_over_nonzero_exit(self):
        """호출 자체가 실패해도, 그 전에 쓴 파일이 있으면 그 사실이 메시지에 드러나야 한다.

        (할당량 계열 문구가 아닌 일반 실패로 둔다. 재시도 중 문제는 TestCallAiQuotaRetry 에서 따로 본다.)
        """
        calls = {"n": 0}
        cr._run_with_hard_timeout = lambda argv, prompt, timeout, env: cr._ProcResult(
            1, "", "simulated process failure")

        def git_fake(argv, **kw):
            calls["n"] += 1
            lines = [] if calls["n"] == 1 else ["!! leaked.txt"]
            return type("R", (), {"returncode": 0, "stdout": "\n".join(lines), "stderr": ""})()
        cr.subprocess.run = git_fake

        ctx = cr.Ctx(dry=False, timeout=30, run_dir=self.tmp / ".cowork" / "runs" / "r1")
        with self.assertRaises(cr.StageError) as c:
            cr.call_ai(ctx, "gemini", "hi", write=False, label="t")
        self.assertIn("leaked.txt", str(c.exception))     # 종료코드 메시지가 아니라 무결성 위반이 보고됨


class TestCli(unittest.TestCase):
    def test_exactly_one_of_ideate_or_slug(self):
        self.assertEqual(cr.main([]), cr.EXIT_USAGE)
        self.assertEqual(cr.main(["--ideate", "--slug", "a-b"]), cr.EXIT_USAGE)

    def test_bad_slug(self):
        self.assertEqual(cr.main(["--slug", "Bad_Slug", "--topic", "x"]), cr.EXIT_USAGE)

    def test_topic_required_when_starting_from_gemini(self):
        self.assertEqual(cr.main(["--slug", "ok-slug"]), cr.EXIT_USAGE)

    def test_timeout_floor(self):
        self.assertEqual(cr.main(["--slug", "ok-slug", "--topic", "x", "--timeout", "5"]), cr.EXIT_USAGE)


import json
import re
import shutil
import tempfile


def fake_proposal(slug):
    return json.dumps({"slug": slug, "title": f"{slug} 서비스", "who_pays": "소상공인",
                       "current_spend": {"what": "대행사", "monthly_krw_low": 300000,
                                         "monthly_krw_high": 900000, "evidence": "https://x.example (2026-12)"},
                       "replacement_price_krw": 39000, "why_one_tenth": "자동화", "mvp_2weeks": "폼",
                       "validation_signal": "결제 3건", "legal_flags": [], "unknowns": ["수요 규모"]})


class IdeateFlow(unittest.TestCase):
    """AI 호출을 고정 응답으로 대체해 선정·등록 흐름을 끝까지 돌린다."""

    SLUGS = {"gemini": "g-idea", "gpt": "p-idea", "claude": "c-idea"}

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / ".cowork").mkdir()
        (self.tmp / ".cowork" / "BOARD.md").write_text(BOARD, encoding="utf-8")
        (self.tmp / ".cowork" / "DECISIONS.md").write_text("# D\n\n## D-001: 첫 결정\n", encoding="utf-8")
        for d in ("research", "proposals", "src"):
            (self.tmp / d).mkdir()
        self.saved = {k: getattr(cr, k) for k in ("ROOT", "BOARD", "DECISIONS", "IDEATION", "call_ai", "ensure_clis")}
        cr.ROOT, cr.BOARD = self.tmp, self.tmp / ".cowork" / "BOARD.md"
        cr.DECISIONS, cr.IDEATION = self.tmp / ".cowork" / "DECISIONS.md", self.tmp / ".cowork" / "ideation"
        cr.ensure_clis = lambda keys, dry=False: None
        self.ctx = cr.Ctx(dry=False, timeout=60, run_dir=self.tmp / "runs")
        self.judge_survive = True
        self.calls = []

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(cr, k, v)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def fake(self, ctx, key, prompt, *, write, label):
        self.calls.append((key, label, write))
        if label == "propose":
            return "```json\n" + fake_proposal(self.SLUGS[key]) + "\n```"
        if label == "attack":
            others = [s for k, s in self.SLUGS.items() if k != key]
            return json.dumps({"attacks": [{"target": s, "reasons": [
                {"reason": f"{s} 실패 {i}", "severity": 3, "basis": "논리"} for i in range(3)]} for s in others]})
        if label == "rebut":
            ids = re.findall(r"id=(\S+)", prompt)
            return json.dumps({"rebuttals": [{"id": i, "conceded": False, "rebuttal": "반박"} for i in ids]})
        if label == "judge":
            out = []
            for block in prompt.split("### 후보 slug=")[1:]:
                slug = block.split("\n", 1)[0].strip()
                ids = re.findall(r"id=(\S+)", block)
                score = 9 if slug == "p-idea" else 6
                out.append({"target": slug, "score": score,
                            "attack_results": [{"id": i, "survived": self.judge_survive} for i in ids]})
            return json.dumps({"verdicts": out})
        raise AssertionError(label)

    def test_full_ideation_registers_top_candidate(self):
        cr.call_ai = self.fake
        self.assertEqual(cr.ideate(self.ctx, push=False), 0)
        self.assertEqual(len(self.calls), 12)                       # 3 + 3 + 3 + 3
        self.assertTrue(all(w is False for _, _, w in self.calls))   # 전부 읽기 전용
        board = cr.BOARD.read_text(encoding="utf-8")
        self.assertIn("`p-idea`", board)                              # 최고 점수 후보
        self.assertIn("DIN-010", board)                               # 픽스처의 최대 번호 DIN-009 다음
        self.assertNotIn("| — | — | — | — | — |", board.split("## Research")[0])
        dec = cr.DECISIONS.read_text(encoding="utf-8")
        self.assertIn("## D-002", dec)
        self.assertIn("p-idea", dec)
        self.assertEqual(len(list(cr.IDEATION.glob("*.md"))), 1)

    def test_no_candidate_survives_means_nothing_registered(self):
        cr.call_ai = self.fake
        self.judge_survive = False
        before = (cr.BOARD.read_text(encoding="utf-8"), cr.DECISIONS.read_text(encoding="utf-8"))
        self.assertEqual(cr.ideate(self.ctx, push=False), cr.EXIT_NO_PICK)
        self.assertEqual(before, (cr.BOARD.read_text(encoding="utf-8"), cr.DECISIONS.read_text(encoding="utf-8")))

    def test_unparseable_response_raises_instead_of_guessing(self):
        cr.call_ai = lambda ctx, key, prompt, *, write, label: "죄송합니다. 답할 수 없습니다."
        with self.assertRaises(ValueError):
            cr.ideate(self.ctx, push=False)

    def test_dry_run_calls_nothing_and_writes_nothing(self):
        cr.call_ai = self.fake
        ctx = cr.Ctx(dry=True, timeout=60, run_dir=self.tmp / "runs")
        before = cr.BOARD.read_text(encoding="utf-8")
        self.assertEqual(cr.ideate(ctx, push=False), 0)
        self.assertEqual(before, cr.BOARD.read_text(encoding="utf-8"))
        self.assertFalse((self.tmp / "runs").exists())


class PipelineFlow(unittest.TestCase):
    """파이프라인의 단계 순서, 중단 판정, 승인 게이트를 시험한다."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / ".cowork").mkdir()
        (self.tmp / ".cowork" / "BOARD.md").write_text(BOARD, encoding="utf-8")
        (self.tmp / ".cowork" / "DECISIONS.md").write_text("# D\n", encoding="utf-8")
        self.saved = {k: getattr(cr, k) for k in ("ROOT", "BOARD", "DECISIONS", "call_ai", "ensure_clis",
                                                  "scaffold", "run_pytest")}
        cr.ROOT, cr.BOARD, cr.DECISIONS = self.tmp, self.tmp / ".cowork" / "BOARD.md", self.tmp / ".cowork" / "DECISIONS.md"
        cr.ensure_clis = lambda keys, dry=False: None
        cr.scaffold = lambda slug, dry: (self.tmp / "research" / slug).mkdir(parents=True, exist_ok=True)
        cr.run_pytest = lambda slug: True
        self.order, self.research_verdict, self.proposal_verdict = [], "- [x] 진행 권장", "- [x] Build 진행"
        self.ctx = cr.Ctx(dry=False, timeout=60, run_dir=self.tmp / "runs")
        cr.call_ai = self.fake

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(cr, k, v)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, rel, body):
        p = self.tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body + "\n" + "내용 " * 80, encoding="utf-8")

    def fake(self, ctx, key, prompt, *, write, label):
        self.order.append(key)
        self.assertTrue(write)
        if key == "gemini":
            self.write("research/my-item/README.md", "# 리서치\n현재 지불 중인 대체 비용\n" + self.research_verdict)
        elif key == "gpt":
            self.write("proposals/my-item/README.md", "# 제안\n" + self.proposal_verdict)
            self.write("marketing/my-item/README.md", "# GTM")
        else:
            self.write("src/my-item/app.py", "x = 1")
        return "ok"

    def run_pipe(self, start="gemini", auto=True):
        return cr.pipeline(self.ctx, "my-item", "주제", start, auto, push=False)

    def test_order_and_board_fallback(self):
        self.assertEqual(self.run_pipe(), 0)
        self.assertEqual(self.order, ["gemini", "gpt", "claude"])
        self.assertTrue(cr.mentions_slug(cr.BOARD.read_text(encoding="utf-8"), "my-item"))

    def test_stop_verdict_halts_before_proposal(self):
        self.research_verdict = "- [x] **중단 권장** — 수요 없음"
        self.assertEqual(self.run_pipe(), cr.EXIT_STOPPED)
        self.assertEqual(self.order, ["gemini"])

    def test_stop_verdict_in_proposal_halts_before_build(self):
        self.proposal_verdict = "- [x] 중단 권장 — 단위 경제학 음수"
        self.assertEqual(self.run_pipe(), cr.EXIT_STOPPED)
        self.assertEqual(self.order, ["gemini", "gpt"])

    def test_gate_declined_skips_build_and_explains_resume(self):
        saved_input, saved_tty = __builtins__["input"] if isinstance(__builtins__, dict) else __builtins__.input, sys.stdin.isatty
        import builtins
        builtins.input = lambda prompt="": "n"
        sys.stdin.isatty = lambda: True
        try:
            self.assertEqual(self.run_pipe(auto=False), 0)
        finally:
            builtins.input = saved_input
            sys.stdin.isatty = saved_tty
        self.assertEqual(self.order, ["gemini", "gpt"])

    def test_gate_without_tty_defaults_to_no(self):
        saved_tty = sys.stdin.isatty
        sys.stdin.isatty = lambda: False
        try:
            self.assertEqual(self.run_pipe(auto=False), 0)
        finally:
            sys.stdin.isatty = saved_tty
        self.assertEqual(self.order, ["gemini", "gpt"])

    def test_resume_from_claude_requires_proposal(self):
        self.assertEqual(self.run_pipe(start="claude"), cr.EXIT_STAGE)
        self.assertEqual(self.order, [])

    def test_resume_from_claude_runs_only_build(self):
        self.write("proposals/my-item/README.md", "- [x] Build 진행")
        self.assertEqual(self.run_pipe(start="claude"), 0)
        self.assertEqual(self.order, ["claude"])

    def test_failing_tests_return_code_and_no_push(self):
        cr.run_pytest = lambda slug: False
        pushed = []
        saved = cr.commit_and_push
        cr.commit_and_push = lambda *a, **k: pushed.append(a) or True
        try:
            self.assertEqual(cr.pipeline(self.ctx, "my-item", "t", "gemini", True, push=True), cr.EXIT_TESTS)
        finally:
            cr.commit_and_push = saved
        self.assertEqual(pushed, [])

    def test_missing_output_fails_stage(self):
        cr.call_ai = lambda ctx, key, prompt, *, write, label: "ok"      # 파일을 만들지 않는 AI
        self.assertEqual(self.run_pipe(), cr.EXIT_STAGE)

    # ── --from gpt / claude 일 때 BOARD 자동 등록 ──
    def board(self):
        return cr.BOARD.read_text(encoding="utf-8")

    def section_of(self, text, slug):
        """슬러그가 들어 있는 '## 구역' 제목을 돌려준다."""
        head = None
        for line in text.splitlines():
            if line.startswith("## "):
                head = line[3:].strip()
            elif cr.mentions_slug(line, slug) and line.lstrip().startswith("|"):
                return head
        return None

    def test_from_gpt_registers_under_proposal_section(self):
        self.write("research/my-item/README.md", "# 리서치\n- [x] 조건부")
        self.assertEqual(self.run_pipe(start="gpt"), 0)
        self.assertTrue(self.section_of(self.board(), "my-item").startswith("Proposal & Review"))
        self.assertIn("**DIN-010**", self.board())                  # DIN-009 다음 번호

    def test_from_claude_registers_under_build_section(self):
        self.write("proposals/my-item/README.md", "- [x] Build 진행")
        self.assertEqual(self.run_pipe(start="claude"), 0)
        self.assertTrue(self.section_of(self.board(), "my-item").startswith("Build"))

    def test_registers_even_if_the_stage_then_fails(self):
        """등록은 단계 시작 전에 한다. 입력 파일이 없어 실패해도 항목은 BOARD 에 남는다."""
        self.assertEqual(self.run_pipe(start="claude"), cr.EXIT_STAGE)
        self.assertIsNotNone(self.section_of(self.board(), "my-item"))

    def test_existing_entry_is_not_duplicated_or_moved(self):
        self.write("research/paused-one/README.md", "# r\n- [x] 조건부")
        self.write("proposals/paused-one/README.md", "- [x] Build 진행")
        before = self.board()
        cr.pipeline(self.ctx, "paused-one", None, "claude", True, push=False)
        self.assertEqual(self.board(), before)                       # Paused 항목을 되살리지 않는다
        self.assertTrue(self.section_of(self.board(), "paused-one").startswith("Paused"))

    def test_second_run_does_not_register_twice(self):
        self.write("proposals/my-item/README.md", "- [x] Build 진행")
        self.run_pipe(start="claude")
        once = self.board()
        self.run_pipe(start="claude")
        self.assertEqual(self.board(), once)
        self.assertEqual(sum(1 for l in once.splitlines() if "`my-item`" in l), 1)

    def test_from_gemini_does_not_preregister(self):
        """Gemini 부터 시작하면 등록은 Gemini 단계 뒤의 기존 경로가 맡는다(Research 구역)."""
        self.assertEqual(self.run_pipe(start="gemini"), 0)
        self.assertTrue(self.section_of(self.board(), "my-item").startswith("Research"))

    def test_dry_run_does_not_touch_board(self):
        before = self.board()
        ctx = cr.Ctx(dry=True, timeout=60, run_dir=self.tmp / "runs")
        cr.pipeline(ctx, "my-item", None, "gpt", True, push=False)
        self.assertEqual(self.board(), before)

    def test_missing_board_section_warns_but_does_not_block(self):
        cr.BOARD.write_text("# BOARD\n\n## Backlog\n\n| ID | 아이템 |\n|---|---|\n| — | — |\n", encoding="utf-8")
        self.write("research/my-item/README.md", "# r\n- [x] 조건부")
        self.assertEqual(self.run_pipe(start="gpt"), 0)               # ValueError 로 죽지 않는다
        self.assertEqual(self.order, ["gpt", "claude"])               # --auto 이므로 구현까지 이어진다

    def test_ensure_board_entry_returns_id_then_none(self):
        self.assertEqual(cr.ensure_board_entry("brand-new", "gpt", "n"), "DIN-010")
        self.assertIsNone(cr.ensure_board_entry("brand-new", "gpt", "n"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
