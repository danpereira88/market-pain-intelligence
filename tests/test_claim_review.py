"""Exercise the installed CLI module in a separate process using synthetic inputs."""
import json
import subprocess
import sys
from pathlib import Path

import pytest


FIXTURES = Path(__file__).resolve().parents[1] / "examples" / "claim-review"


def cli(*args, answers=""):
    return subprocess.run([sys.executable, "-m", "mpi.cli", "claim-review", *map(str, args)],
                          input=answers, text=True, capture_output=True, timeout=10)


def test_two_modes_and_comparison(tmp_path):
    case = FIXTURES / "case-1.json"
    manual = cli("run", case, "--reviewer", "M", "--mode", "manual",
                 answers="y\nsupported\ny\nSame population, count and period.\ny\n0\n")
    assisted = cli("run", case, "--reviewer", "C", "--mode", "assisted",
                   answers="Rechecked denominator\ny\nsupported\ny\nExact count in context.\ny\n7\n")
    assert manual.returncode == assisted.returncode == 0
    assert "inspect scope" not in manual.stderr
    for cue in ["segment:", "date:", "metric/unit:", "release state:", "attribution:"]:
        assert cue in assisted.stderr
    record = json.loads(assisted.stdout)
    assert record["case"] == json.loads(case.read_text())
    assert record["outside_seconds"] == 7 and record["elapsed_seconds"] >= 7
    log = tmp_path / "trials.jsonl"
    log.write_text(manual.stdout + assisted.stdout)
    result = cli("compare", log)
    assert result.returncode == 0
    summary = json.loads(result.stdout)
    assert summary["url_present_cases"] == 1
    assert summary["verdict_counts"]["manual"]["supported"] == 1
    assert summary["median_elapsed_seconds"]["assisted"] == record["elapsed_seconds"]
    record["reviewer"] = "M"
    log.write_text(manual.stdout + json.dumps(record))
    assert cli("compare", log).returncode != 0
    record["reviewer"] = "C"
    record["case"]["context"] += " Different source material."
    log.write_text(manual.stdout + json.dumps(record))
    assert cli("compare", log).returncode != 0


@pytest.mark.parametrize("excerpt,context", [("", ""), ("Exact", "Different text"), ("Exact", "Exact")])
def test_missing_evidence_abstains(tmp_path, excerpt, context):
    path = tmp_path / "case.json"
    path.write_text(json.dumps(dict(case_id="dev", group="sample", claim="Sample claim",
                                    excerpt=excerpt, context=context)))
    result = cli("run", path, "--mode", "assisted", "--reviewer", "C", answers="\ny\n0\n")
    assert result.returncode == 0
    assert json.loads(result.stdout)["verdict"] == "not established"
    assert "Reviewer verdict" not in result.stderr


@pytest.mark.parametrize("answers,verdict", [
    ("\nn\nScope uncertain.\ny\n0\n", "not established"),
    ("\ny\ncontradicted\nn\nDifferent populations.\ny\n0\n", "not established"),
    ("\ny\ncontradicted\ny\nExplicit beta-only status for the same period.\ny\n0\n", "contradicted"),
])
def test_ambiguity_and_explicit_contradiction(answers, verdict):
    result = cli("run", FIXTURES / "case-2.json", "--mode", "assisted", "--reviewer", "C", answers=answers)
    assert result.returncode == 0
    assert json.loads(result.stdout)["verdict"] == verdict


def test_interrupted_run_or_incomplete_comparison_emits_nothing(tmp_path):
    result = cli("run", FIXTURES / "case-1.json", "--mode", "manual", "--reviewer", "M")
    assert result.returncode != 0 and not result.stdout
    log = tmp_path / "empty"
    log.touch()
    result = cli("compare", log)
    assert result.returncode != 0 and not result.stdout


def test_duplicate_claim_rejected_before_prompt(tmp_path):
    case = tmp_path / "duplicate.json"
    case.write_text('{"case_id":"dev","group":"g","claim":"one","claim":"two"}')
    result = cli("run", case, "--mode", "manual", "--reviewer", "M")
    assert result.returncode != 0 and not result.stdout
    assert "Duplicate JSON field: claim" in result.stderr
