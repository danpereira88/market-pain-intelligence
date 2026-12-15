"""Inspect explicitly selected npm manifests and JS/TS source files at a pinned commit."""
import json
import os
import re
from pathlib import PurePosixPath
from urllib.parse import quote

import click
import requests

from .http import DEFAULT_UA

LIMIT = 256 * 1024
NAME = r"[a-z0-9][a-z0-9._-]*"
SOURCE = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts"}
CONTEXT = re.compile(
    r"(?:^|[/._-])(?:examples?|samples?|demos?|templates?|tutorials?|tests?|specs?|"
    r"fixtures?|mocks?|docs?|stories|storybook|playgrounds?|sandboxes?)(?=$|[/._-])", re.I
)
SECTIONS = ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies")


class Unavailable(ValueError):
    pass


def fetch(session, url, *, token=None, params=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    with session.get(url, params=params, headers=headers, stream=True,
                     allow_redirects=False, proxies=requests.utils.get_environ_proxies(url),
                     timeout=(5, 15)) as response:
        if response.status_code != 200:
            raise Unavailable(f"HTTP {response.status_code}")
        body = bytearray()
        for chunk in response.iter_content(8192):
            body.extend(chunk)
            if len(body) > LIMIT:
                raise Unavailable("response exceeded 256 KiB")
        return body.decode("utf-8-sig")


def strings(value, limit):
    return (isinstance(value, list) and 0 < len(value) <= limit
            and all(isinstance(v, str) and v for v in value))


def validate(config):
    if not isinstance(config, dict):
        raise ValueError("expected a JSON object")
    packages = config.get("packages")
    candidates = config.get("candidates")
    if not isinstance(packages, dict) or not 1 <= len(packages) <= 64:
        raise ValueError("packages must map 1–64 npm identifiers to provider labels")
    for name, label in packages.items():
        if not re.fullmatch(fr"(?:@{NAME}/)?{NAME}", name) or not isinstance(label, str) or not label:
            raise ValueError("invalid npm identifier or provider label")
    if not isinstance(candidates, list) or not 1 <= len(candidates) <= 16:
        raise ValueError("expected 1–16 candidates")
    for candidate in candidates:
        if not isinstance(candidate, dict):
            raise ValueError("expected a candidate object")
        repo, ref, paths = (candidate.get(key) for key in ("repo", "ref", "paths"))
        if not isinstance(repo, str) or not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", repo) or repo.split("/")[1] in {".", ".."}:
            raise ValueError("expected repo as owner/name")
        if not isinstance(ref, str) or not re.fullmatch(r"[\w./-]{1,255}", ref) or ".." in ref or ref == ".":
            raise ValueError("expected an explicit branch, tag or commit")
        if not strings(paths, 32):
            raise ValueError("expected 1–32 paths per candidate")
        for path in paths:
            if any(part in {"", ".", ".."} for part in path.split("/")) or not re.fullmatch(r"[\w@+./()\[\] -]{1,512}", path):
                raise ValueError("expected a literal repository-relative path")


# Tokenize before matching so comments and quoted examples cannot become imports.
LEX = re.compile(r"""//[^\n]*|/\*[\s\S]*?(?:\*/|\Z)|`(?:\\[\s\S]|[^`\\])*(?:`|\Z)|"""
                 r"""'(?:\\[\s\S]|[^'\\\n])*(?:'|(?=\n)|\Z)|"(?:\\[\s\S]|[^"\\\n])*(?:"|(?=\n)|\Z)|"""
                 r"""[\w$]+|\s+|.""")
BINDING = r"[\w$]+"
NAMED = rf"\{{ (?:{BINDING}(?: as {BINDING})?(?: , {BINDING}(?: as {BINDING})?)* (?:, )?)?\}}"
GROUP = rf"(?:{NAMED}|\* as {BINDING})"
CLAUSE = rf"(?:{BINDING}(?: , {GROUP})?|{GROUP})"
STATIC = re.compile(rf"^import (?:{CLAUSE} from )?$")


def imports(source, packages):
    # Restrict static imports to a statement start. Match calls with literal arguments only.
    tokens = []
    line = 1
    for match in LEX.finditer(source):
        word = match.group()
        if not word.isspace() and not word.startswith(("//", "/*")):
            tokens.append((word, line))
        line += word.count("\n")
    for i, (word, number) in enumerate(tokens):
        if len(word) < 3 or word[0] not in "\"'" or word[-1] != word[0]:
            continue
        spec = word[1:-1]
        package = "/".join(spec.split("/")[:2]) if spec.startswith("@") else spec.split("/")[0]
        if package not in packages:
            continue
        before = [t for t, _ in tokens[max(0, i-128):i]]
        call = (before[-2:] in (["import", "("], ["require", "("])
                and before[-3:-2] not in (["."], ["?."])
                and i+1 < len(tokens) and tokens[i+1][0] == ")")
        if "import" in before:
            start = len(before) - 1 - before[::-1].index("import")
            prefix = before[start:]
            static = STATIC.fullmatch(" ".join(prefix) + " ") and before[start-1:start] != ["."]
        else:
            static = False
        if call or static:
            yield package, number, spec


def observations(candidate, packages, session, token):
    repo, ref = candidate["repo"], candidate["ref"]
    sha = None
    api = f"https://api.github.com/repos/{repo}"

    def row(kind, detail, path=None, line=None, package=None):
        url = f"https://github.com/{repo}/blob/{sha}/{quote(path)}" if sha and path else None
        return dict(repo=repo, ref=ref, sha=sha, path=path, line=line,
                    permalink=f"{url}#L{line}" if url and line else url,
                    package=package, provider=packages.get(package), kind=kind, detail=detail)

    try:
        if token and json.loads(fetch(session, api, token=token)).get("private") is not False:
            raise Unavailable("public repository required")
        url = f"{api}/commits/{quote(ref, safe='')}"
        resolved = json.loads(fetch(session, url, token=token, params={"per_page": 1}))
        if not isinstance(resolved, dict) or not re.fullmatch(r"[a-f0-9]{40}", str(resolved.get("sha"))):
            raise Unavailable("invalid commit response")
        sha = resolved["sha"]
    except (ValueError, requests.RequestException, AttributeError) as exc:
        yield row("ref_unavailable", str(exc) if isinstance(exc, Unavailable) else "could not read commit metadata")
        return

    for path in sorted(set(candidate["paths"])):
        file = PurePosixPath(path)
        ambiguous = (CONTEXT.search(repo.split("/")[1] + "/" + path) is not None
                     or file.name.endswith((".d.ts", ".d.mts", ".d.cts"))
                     or ".config." in file.name)
        if file.name != "package.json" and file.suffix not in SOURCE:
            yield row("unsupported_path", "expected package.json or JS/TS source", path)
            continue
        try:
            source = fetch(session, f"https://raw.githubusercontent.com/{repo}/{sha}/{quote(path)}")
            found = False
            if file.name == "package.json":
                manifest = json.loads(source)
                if not isinstance(manifest, dict) or any(not isinstance(manifest.get(s, {}), dict) for s in SECTIONS):
                    raise Unavailable("invalid manifest dependency sections")
                for section in SECTIONS:
                    for package in sorted(packages.keys() & manifest.get(section, {}).keys()):
                        found = True
                        yield row("ambiguous_declaration" if ambiguous else "declaration", section, path, package=package)
            else:
                for package, line, spec in imports(source, packages):
                    found = True
                    yield row("ambiguous_import" if ambiguous else "source_import", spec, path, line, package)
            if not found:
                yield row("no_match", "no configured declaration or supported literal import found in this file", path)
        except (ValueError, requests.RequestException) as exc:
            yield row("file_unavailable", str(exc) if isinstance(exc, Unavailable) else "unreadable UTF-8, JSON or network response", path)


@click.command()
@click.argument("config", type=click.File("r", encoding="utf-8"))
@click.option("--use-github-token", is_flag=True, help="Use an already configured GITHUB_TOKEN for public metadata.")
def main(config, use_github_token):
    """Print package evidence as JSON Lines for candidates in CONFIG."""
    try:
        data = json.load(config)
        validate(data)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    token = os.getenv("GITHUB_TOKEN") if use_github_token else None
    if use_github_token and not token:
        raise click.ClickException("GITHUB_TOKEN is unset")
    with requests.Session() as session:
        session.trust_env = False  # avoid implicit netrc credentials
        session.verify = os.getenv("REQUESTS_CA_BUNDLE") or os.getenv("CURL_CA_BUNDLE") or True
        session.headers["User-Agent"] = DEFAULT_UA
        for candidate in data["candidates"]:
            for record in observations(candidate, data["packages"], session, token):
                click.echo(json.dumps(record, sort_keys=True))


if __name__ == "__main__":
    main()
