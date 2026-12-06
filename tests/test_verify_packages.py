import json

import requests
from click.testing import CliRunner

from mpi.verify_packages import main

SHA = "a" * 40
PACKAGE = "@tools/client"
API = "https://api.github.com/repos/acme/mobile/commits/"
RAW = f"https://raw.githubusercontent.com/acme/mobile/{SHA}/"


def test_offline_cli(monkeypatch):
    paths = ["app.ts", "examples/app.ts", "package.json", "absent.js", "app.ts", "similar.js"]
    config = {"packages": {PACKAGE: "Tools", "unimported": "Other"}, "candidates": [
        {"repo": "acme/mobile", "ref": "feature/dev", "paths": paths},
        {"repo": "acme/mobile", "ref": "absent", "paths": paths},
    ]}
    replies = {
        API + "feature%2Fdev": json.dumps({"sha": SHA}),
        RAW + "app.ts": "// import '@tools/client';\nimport { create } from '@tools/client/ui';",
        RAW + "examples/app.ts": "const value = require('@tools/client');",
        RAW + "similar.js": """import '@tools/client-extra';
const sample = "require('@tools/client')";
/* import 'unimported' */""",
        RAW + "package.json": json.dumps({"dependencies": {PACKAGE: "1", "unimported": "2"}}),
    }
    calls = []

    def get(self, url, **kwargs):
        calls.append(url)
        assert kwargs["allow_redirects"] is False
        response = requests.Response()
        response.status_code = 200 if url in replies else 404
        response._content = replies.get(url, "").encode()
        response._content_consumed = True
        return response

    monkeypatch.setattr(requests.Session, "get", get)
    result = CliRunner().invoke(main, ["-"], input=json.dumps(config))
    assert result.exit_code == 0, result.exception
    rows = [json.loads(line) for line in result.output.splitlines()]
    assert sorted(r["kind"] for r in rows) == sorted([
        "source_import", "ambiguous_import", "no_match", "declaration", "declaration",
        "ref_unavailable", "file_unavailable"])
    app, = [r for r in rows if r["kind"] == "source_import"]
    assert (app["package"], app["line"], app["detail"]) == (PACKAGE, 2, PACKAGE + "/ui")
    assert app["permalink"] == f"https://github.com/acme/mobile/blob/{SHA}/app.ts#L2"
    assert {r["kind"] for r in rows if r["package"] == "unimported"} == {"declaration"}
    assert rows[-1]["sha"] is None and rows[-1]["detail"] == "HTTP 404"
    assert set(calls) == set(replies) | {RAW + "absent.js", API + "absent"}
    assert len(calls) == len(set(calls))


def test_rejects_traversal_before_fetch():
    data = {"packages": {"pkg": "Provider"}, "candidates": [
        {"repo": "a/b", "ref": "main", "paths": ["../app.js"]}]}
    result = CliRunner().invoke(main, ["-"], input=json.dumps(data))
    assert result.exit_code and "repository-relative" in result.output
