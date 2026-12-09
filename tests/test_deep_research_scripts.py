#!/usr/bin/env python3
"""Tests for the deep-research provenance and render scripts (docs/DEEP_RESEARCH.md)."""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / "scripts"
ROAD = "서울특별시 서초구 반포대로"


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sys.path.insert(0, str(REPO_ROOT / "src"))
from firm_analyzer.core import segmentation as seg  # noqa: E402

log_cli = load_script("deep_research_log")
render = load_script("deep_research_render")


def run_log(*args) -> str:
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT / "src")}
    return subprocess.run(
        [sys.executable, str(SCRIPTS / "deep_research_log.py"), *map(str, args)],
        check=True, capture_output=True, text=True, cwd=REPO_ROOT, env=env,
    ).stdout


def read_log(directory: Path) -> dict:
    return json.loads((directory / "research_log.json").read_text(encoding="utf-8"))


@pytest.fixture
def firm_dir(tmp_path):
    directory = tmp_path / "firm"
    run_log("init", directory, "--firm", "AI Agent Lab 연구소", "--year", 2026,
            "--kind", "중견기업", "--address", ROAD)
    return directory


def roster(rows):
    return pd.DataFrame(rows, columns=["업종구분", "업체명", "소재지"])


def test_new_logs_are_v3(firm_dir):
    assert read_log(firm_dir)["method_version"] == "deep-research-v3"


def test_a_new_profile_needs_facts_and_no_hiring_section(firm_dir):
    log = read_log(firm_dir)
    assert "facts.json is missing" in render.record_problems(firm_dir, log, "")[0]
    facts = {"employees": {"count": 12, "as_of": "2026-12"}, "revenue": None, "alerts": []}
    (firm_dir / "facts.json").write_text(json.dumps(facts), encoding="utf-8")
    assert render.record_problems(firm_dir, log, "## 사업 분야\n") == []
    assert "채용" in render.record_problems(firm_dir, log, "## 채용·전문연구요원\n")[0]
    facts["employees"]["count"] = "51~300"
    (firm_dir / "facts.json").write_text(json.dumps(facts), encoding="utf-8")
    assert "employees.count" in render.record_problems(firm_dir, log, "")[0]
    (firm_dir / "facts.json").write_text("{", encoding="utf-8")
    assert "not JSON" in render.record_problems(firm_dir, log, "")[0]


def test_older_profiles_render_without_facts(firm_dir):
    log = {**read_log(firm_dir), "method_version": "deep-research-v2"}
    assert render.record_problems(firm_dir, log, "## 채용·전문연구요원\n") == []


def test_script_read_is_cited_as_the_page(firm_dir):
    run_log("step", firm_dir, "--action", "read", "--target", "https://alpha.example/_nuxt/D5tX.js",
            "--cite", "https://alpha.example/about", "--found", "회사 소개 문구")
    log = read_log(firm_dir)
    assert log["steps"][-1]["query_or_url"] == "https://alpha.example/_nuxt/D5tX.js"
    assert log["steps"][-1]["cite"] == "https://alpha.example/about"
    listed = render.sources(log)
    assert "(https://alpha.example/about)" in listed
    assert "_nuxt" not in listed


def test_cite_must_be_a_url(firm_dir):
    with pytest.raises(subprocess.CalledProcessError):
        run_log("step", firm_dir, "--action", "read", "--target", "https://alpha.example/a.js",
                "--cite", "the about page", "--found", "x")


def test_failed_cited_read_is_not_a_source(firm_dir):
    run_log("step", firm_dir, "--action", "read", "--target", "https://alpha.example/a.js",
            "--cite", "https://alpha.example/about", "--failed", "--found", "nothing found: 403")
    assert render.sources(read_log(firm_dir)) == ""


def test_withdrawn_read_stays_logged_but_is_not_a_source(firm_dir, tmp_path):
    run_log("step", firm_dir, "--action", "read", "--target", "https://closed.example/report/viewer.do?no=1",
            "--cite", "https://closed.example/main.do?no=1", "--found", "매출 10억원")
    run_log("step", firm_dir, "--action", "read", "--target", "https://open.example/ir", "--found", "매출 약 10억원")
    before = read_log(firm_dir)["steps"][0]
    with pytest.raises(subprocess.CalledProcessError):  # nothing matches
        run_log("withdraw", firm_dir, "--match", "other.example", "--reason", "x")
    run_log("withdraw", firm_dir, "--match", "/report/viewer.do", "--reason", "robots.txt")
    log = read_log(firm_dir)
    withdrawn = log["steps"][0].pop("withdrawn")
    assert withdrawn["reason"] == "robots.txt"
    assert withdrawn["at"]
    assert log["steps"][0] == before  # the read and its time are kept
    assert "withdrawn" not in log["steps"][1]
    listed = render.sources(read_log(firm_dir))
    assert "closed.example" not in listed
    assert "(https://open.example/ir)" in listed
    run_log("run-log", tmp_path)
    assert "| 0 | 1 | 0 | incomplete |" in (tmp_path / "RUN_LOG.md").read_text(encoding="utf-8")


def test_finish_records_identity(firm_dir):
    with pytest.raises(subprocess.CalledProcessError):
        run_log("finish", firm_dir, "--disambiguation", "x")  # --identity is required
    out = json.loads(run_log("finish", firm_dir, "--identity", "low", "--disambiguation", "x"))
    assert out["identity"] == "low"
    assert read_log(firm_dir)["identity"] == "low"


def test_identity_caps_axis_confidence_but_not_profile():
    segmentation = {"confidence": {"job_industry": "high", "sector": "medium", "verticals": "low",
                                   "business_model": "medium", "value_chain": "low", "profile": "high"}}
    assert render.identity_problems(segmentation, {"identity": "medium"}) == [
        "confidence.job_industry is high but identity is medium"]
    assert render.identity_problems(segmentation, {"identity": "high"}) == []
    assert len(render.identity_problems(segmentation, {"identity": "low"})) == 3


def test_v1_logs_are_not_identity_checked():
    segmentation = {"confidence": {"job_industry": "high"}}
    assert render.identity_problems(segmentation, {"method_version": "deep-research-v1"}) == []


def test_roster_neighbours_skips_moves_renames_and_other_roads():
    previous = roster([
        ("벤처기업부설연구소", "(주)이스트 A.I. Human Lab (연구소)", ROAD),
        ("벤처기업부설연구소", "베타(주) 연구소", ROAD),       # still listed, as ㈜베타
        ("벤처기업부설연구소", "감마 연구소", ROAD),           # moved to 강남구
    ])
    current = roster([
        ("중견기업", "AI Agent Lab 연구소", ROAD),
        ("중소기업", "㈜베타 연구소", ROAD),
        ("중소기업", "감마 연구소", "서울특별시 강남구 테헤란로"),
        ("중소기업", "델타 연구소", ROAD + "22길"),             # a different road
    ])
    gone, new, stayed = log_cli.roster_neighbours(previous, current, ROAD)
    assert [r["업체명"] for r in gone] == ["(주)이스트 A.I. Human Lab (연구소)"]
    assert [r["업체명"] for r in new] == ["AI Agent Lab 연구소"]
    assert [r["업체명"] for r in stayed] == ["㈜베타 연구소"]


def test_unnamed_row_already_listed_last_year_shows_as_stayed():
    previous = roster([("벤처기업부설연구소", "인공지능 연구소", ROAD), ("벤처기업부설연구소", "알파(주) 연구소", ROAD)])
    current = roster([("중소기업", "인공지능 연구소", ROAD)])
    gone, new, stayed = log_cli.roster_neighbours(previous, current, ROAD)
    assert [r["업체명"] for r in gone] == ["알파(주) 연구소"]
    assert new == []
    assert [r["업체명"] for r in stayed] == ["인공지능 연구소"]


def test_roster_diff_summary_counts_past_the_cap():
    rows = [{"업종구분": "중소기업", "업체명": f"firm{i}"} for i in range(log_cli.ROSTER_DIFF_NAMES + 2)]
    summary = log_cli.roster_diff_summary(rows, [], 2025, 2026)
    assert summary.startswith("gone since 2025: firm0 [중소기업]")
    assert "… +2 more" in summary
    assert "| new in 2026: none |" in summary
    assert summary.endswith("here in both years: none")
    assert log_cli.roster_diff_summary([], [], 2025, 2026).startswith("no firm listed")


def test_roster_diff_logs_a_step(firm_dir, tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    columns = ["연번", "업종구분", "업체명", "소재지", "배정인원", "관할청"]
    pd.DataFrame([
        ["1", "벤처기업부설연구소", "(주)이스트 A.I. Human Lab (연구소)", ROAD, "총괄배정", "서울"],
        ["2", "벤처기업부설연구소", "엡실론 연구소", ROAD, "총괄배정", "서울"],
    ], columns=columns).to_csv(data / "2025_전문연구요원_인원배정.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame([
        ["1", "중견기업", "AI Agent Lab 연구소", ROAD, "2", "서울"],
        ["2", "중소기업", "엡실론 연구소", ROAD, "총괄배정", "서울"],
    ], columns=columns).to_csv(data / "2026_전문연구요원_인원배정.csv", index=False, encoding="utf-8-sig")

    out = json.loads(run_log("roster-diff", firm_dir, "--data", data))
    assert [r["업체명"] for r in out["gone_since_2025"]] == ["(주)이스트 A.I. Human Lab (연구소)"]
    assert [r["업체명"] for r in out["here_in_both_years"]] == ["엡실론 연구소"]
    step = read_log(firm_dir)["steps"][-1]
    assert step["action"] == "roster"
    assert step["query_or_url"].endswith(f"@ {ROAD}")
    assert "gone since 2025: (주)이스트 A.I. Human Lab (연구소)" in step["found"]
    assert "new in 2026: AI Agent Lab 연구소 [중견기업]" in step["found"]
    assert step["found"].endswith("here in both years: 엡실론 연구소 [중소기업]")
    assert render.sources(read_log(firm_dir)) == ""  # a roster comparison is not a web source


def test_roster_diff_needs_the_previous_roster(firm_dir, tmp_path):
    with pytest.raises(subprocess.CalledProcessError):
        run_log("roster-diff", firm_dir, "--data", tmp_path)


def test_run_log_shows_identity(firm_dir, tmp_path):
    run_log("finish", firm_dir, "--identity", "medium", "--disambiguation", "x")
    run_log("run-log", tmp_path)
    table = (tmp_path / "RUN_LOG.md").read_text(encoding="utf-8")
    assert "| identity | relabelled |" in table
    assert "| deep-research-v3 | medium | – |" in table


CURRENT_TAXONOMY = str(seg.load_taxonomy()["version"])


def test_init_records_the_taxonomy_version(firm_dir):
    assert log_cli.taxonomy_version() == CURRENT_TAXONOMY
    assert read_log(firm_dir)["taxonomy_version"] == CURRENT_TAXONOMY


def test_review_records_a_relabel(firm_dir, tmp_path):
    with pytest.raises(subprocess.CalledProcessError):  # not finished yet
        run_log("review", firm_dir, "--taxonomy-version", 3, "--note", "x")
    run_log("finish", firm_dir, "--identity", "high", "--disambiguation", "x")
    with pytest.raises(subprocess.CalledProcessError):  # not a segmentation key
        run_log("review", firm_dir, "--taxonomy-version", 3, "--changed", "colour", "--note", "x")
    run_log("review", firm_dir, "--taxonomy-version", 3, "--note", "v3 규칙 해당 없음")
    assert log_cli.last_relabel(read_log(firm_dir)) is None
    run_log("review", firm_dir, "--taxonomy-version", 3, "--changed", "business_model",
            "--changed", "business_model", "--note", "교재 판매 → content_sales")
    reviews = read_log(firm_dir)["reviews"]
    assert [r["changed"] for r in reviews] == [[], ["business_model"]]
    assert render.last_relabel(read_log(firm_dir)) == reviews[1]
    run_log("run-log", tmp_path)
    table = (tmp_path / "RUN_LOG.md").read_text(encoding="utf-8")
    assert f"| high | {reviews[1]['reviewed_at']} |" in table


def test_labels_must_follow_the_current_taxonomy():
    taxonomy = {"version": 3}
    started_now = {"taxonomy_version": "3"}
    assert render.taxonomy_problems({"taxonomy_version": "3"}, started_now, taxonomy) == []
    assert "missing" in render.taxonomy_problems({}, started_now, taxonomy)[0]
    assert "is 2 but" in render.taxonomy_problems({"taxonomy_version": "2"}, started_now, taxonomy)[0]


def test_a_newer_taxonomy_needs_a_review():
    taxonomy = {"version": 3}
    labels = {"taxonomy_version": "3"}
    unrecorded = {}  # logs from before init recorded the version were labelled under v2
    assert "no review" in render.taxonomy_problems(labels, unrecorded, taxonomy)[0]
    reviewed = {"reviews": [{"reviewed_at": "2026-11-15T19:40:00+09:00", "taxonomy_version": "3",
                             "changed": [], "note": "x"}]}
    assert render.taxonomy_problems(labels, reviewed, taxonomy) == []
