# Verify package evidence from public GitHub repositories

After installing the project, save a JSON configuration and run:

```sh
python -m mpi.verify_packages candidates.json > evidence.jsonl
```

For example, this configuration checks one file for an npm declaration:

```json
{"packages":{"loose-envify":"loose-envify"},"candidates":[{"repo":"react/react","ref":"v18.2.0","paths":["packages/react/package.json"]}]}
```

Each package key is an exact npm identifier, and its value is your provider label. Add literal JS/TS file paths to inspect imports. A run accepts up to 64 packages, 16 candidates and 32 paths per candidate. It resolves each explicit ref once and reads each distinct supported path once at that SHA. Requests have a 256 KiB decoded body limit, with no redirects or retries. No directory traversal or repository search occurs. Runs are anonymous by default. With owner approval, pass `--use-github-token` to use an existing `GITHUB_TOKEN` for GitHub API metadata. This adds one public visibility check per candidate. Source requests are anonymous.

Each stdout line is a JSON observation. Group by repo, SHA and package. A `declaration` records a matching dependency section. If this is the only evidence, the supplied paths establish a declaration only. A `source_import` records the line containing the literal package specifier in a supported static import, dynamic import or CommonJS require call. Scoped and unscoped package subpaths match their base identifier. Recognized example, template, demo, documentation and test naming patterns produce `ambiguous_import` or `ambiguous_declaration`. Review repository purpose and file context manually, since a sample can have an ordinary name.

The scanner recognizes common literal forms using tokens. It can miss aliases, type imports, re-exports, computed specifiers and complex syntax. Regex literals, JSX text and nested template literals can confuse token matching. It does not resolve shadowed bindings or establish execution. Manifest observations link to the file and source matches link to the line. `no_match` applies only to the scanned file. `unsupported_path`, `ref_unavailable` and `file_unavailable` describe coverage gaps. These records allow partial runs to finish with exit code zero. Invalid configuration exits nonzero. Static observations do not establish deployment, customer status, wallet counts or market share.
