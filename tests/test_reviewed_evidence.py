import json
import socket
from pathlib import Path

import pytest
from click.testing import CliRunner

from mpi.cli import main


LEDGER = Path(__file__).resolve().parents[1] / "examples" / "reviewed-workflows.jsonl"


def invoke(records):
    data = "".join(json.dumps(record) + "\n" for record in records)
    return CliRunner().invoke(main, ["export-reviewed", "-"], input=data)


@pytest.fixture
def records():
    return [json.loads(line) for line in LEDGER.read_text().splitlines()]


def test_export_preserves_all_fields_and_versions_offline(records, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("offline export attempted a network connection")

    monkeypatch.setattr(socket.socket, "connect", unexpected)
    result = invoke(reversed(records))
    assert result.exit_code == 0, result.output
    exported = [json.loads(line) for line in result.output.splitlines()]
    assert exported == sorted(records, key=lambda r: (r["observation_id"], r["version"]))
    assert invoke(exported).output == result.output
    overtime = [r for r in exported if r["product"] == "Overtime"]
    assert {r["provider"] for r in overtime} == {"Biconomy", "Particle Network"}
    smart = [r for r in overtime if r["provider"] == "Biconomy"]
    assert [r["version"] for r in smart] == [1, 2]
    assert smart[0]["operation"] != smart[1]["operation"]
    assert all(r["deployment"] == "unknown" and r["package"] is None for r in overtime)


def test_reviewed_code_and_documented_roles(records):
    output = invoke(records)
    assert output.exit_code == 0
    rows = {r["observation_id"]: r for r in map(json.loads, output.output.splitlines())}
    app = rows["gensyn.node-authorization"]
    assert (app["verdict"], app["deployment"]) == ("supported_app_code", "testnet")
    assert app["call_site"]["url"] != app["caller"]["url"]
    sample = rows["privy.pwa-signing"]
    assert sample["package"]["identifier"] == "@privy-io/react-auth"
    assert (sample["verdict"], sample["deployment"]) == ("excluded", "unknown")
    assert rows["zelta.device-signing"]["deployment"] == "prelaunch"
    assert rows["yom.social-wallet"]["contradictions"]
    assert rows["virtuals.cli-alchemy"]["provider_role"] == "EVM RPC"
    assert rows["virtuals.cli-privy"]["provider_role"] == "Wallet authentication and signing"


def test_incomplete_evidence_retains_uncertainty(records):
    row = dict(records[0], verdict="unclear", repository_purpose="unknown",
               uncertainty="Only the public overview was available for this review.")
    result = invoke([row])
    assert result.exit_code == 0
    assert json.loads(result.output) == row


@pytest.mark.parametrize("failure", ["mutable", "no_line", "reversed_lines", "missing_caller",
                                    "missing_site", "same_anchor", "example", "date", "live", "schema"])
def test_invalid_claim_rejects_entire_export(records, failure):
    app = next(r for r in records if r["verdict"] == "supported_app_code")
    url = app["call_site"]["url"]
    if failure == "mutable":
        app["call_site"]["url"] = url.replace(url.split("/blob/")[1].split("/")[0], "main")
    elif failure == "no_line":
        app["caller"]["url"] = url.split("#")[0]
    elif failure == "reversed_lines":
        app["call_site"]["url"] = url.split("#")[0] + "#L20-L2"
    elif failure == "missing_caller":
        del app["caller"]
    elif failure == "missing_site":
        del app["call_site"]
    elif failure == "same_anchor":
        app["caller"] = app["call_site"]
    elif failure == "example":
        app["repository_purpose"] = "example"
    elif failure == "date":
        app["observed_on"] = "2026-02-30"
    elif failure == "live":
        app["deployment"] = "reported_live"
    else:
        app["schema_version"] = 2
    result = invoke([records[0], app])
    assert result.exit_code != 0
    assert "line 2:" in result.output
    assert not any(line.startswith("{") for line in result.output.splitlines())


@pytest.mark.parametrize("change", ["duplicate", "missing_prior", "backdated"])
def test_rejects_inconsistent_history(records, change):
    first, second = [r for r in records if r["observation_id"] == "overtime.smart-account"]
    if change == "duplicate":
        second["version"] = first["version"]
    elif change == "missing_prior":
        second["version"] = 3
    else:
        second["observed_on"] = "2026-12-14"
    assert invoke([first, second]).exit_code != 0


@pytest.mark.parametrize("field", ["product", "workflow", "provider", "provider_role"])
def test_repurposed_identity_fails_before_cli_emits_records(records, field):
    second = next(r for r in records if r["version"] == 2)
    second[field] = "Changed identity"
    result = invoke(records)
    assert result.exit_code != 0
    assert result.output.strip() == f"Error: overtime.smart-account v2: {field} changed; use a new observation_id"


def test_revised_evidence_and_deployment_keep_identity(records):
    first, second = [r for r in records if r["observation_id"] == "overtime.smart-account"]
    second["deployment"] = "unknown"
    first["deployment"] = "prelaunch"  # Exercise a status revision in this test input only.
    result = invoke([first, second])
    assert result.exit_code == 0
    assert list(map(json.loads, result.output.splitlines())) == [first, second]
