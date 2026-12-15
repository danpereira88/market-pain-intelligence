# Export manually reviewed evidence

From the repository root after installing MPI, run:

```sh
mpi export-reviewed examples/reviewed-workflows.jsonl
```

The command reads a UTF-8 JSON object per line (or stdin with `-`), validates the entire ledger, and writes canonical JSONL to stdout. Redirect stdout to a different file to keep a copy. Errors go to stderr and exit nonzero before any records are emitted. No network, database or model is involved.

## Authoring a record

- Set `schema_version` to 1. The pair `observation_id`, `version` identifies an immutable review. Keep `product`, `workflow`, `provider` and `provider_role` stable across versions of an ID. Append a complete new version when the operation, evidence or deployment changes. For a correction to any identity field, retain the old record and start a distinct ID at version 1. Reference the earlier ID in the new record’s uncertainty or provenance note where relevant. A full ledger must contain every version from 1 with nondecreasing `observed_on` dates. Keep earlier lines in version control. The exporter cannot detect deletion of the last version without an earlier snapshot.
- Use the calendar date of review (YYYY-MM-DD). The fixture dates record when sources were reviewed, not when a product launched. The two Overtime smart-account versions show successive same-day reviews of the overview and the migration guide.
- Describe `product`, `workflow`, `provider`, `provider_role` and the specific `operation` in your own words. Set `package` to null when unverified, otherwise record its identifier and the binding's participation. An import by itself supports a package observation.
- Set `repository_purpose` to first_party_app, example, sdk, documentation or unknown. Record a manual `verdict` of supported_app_code, documented, excluded or unclear. For supported_app_code, supply separate code sources for `call_site` and `caller` covering the invoked operation and caller or context in first-party application code.
- Include at least one source with `kind`, `url` and a factual `note`. Code URLs encode the GitHub owner, repository, full commit SHA, path and positive line or line range. Non-code kinds are product_account, documentation, release, deployment_report and other. For incomplete access, cite the available provenance, use unclear and describe the gap in `uncertainty`. Record conflicting or limiting sources in `contradictions`, or use an empty list.
- Review `deployment` separately: unknown, testnet, prelaunch, historical or reported_live. The last requires an explicit deployment_report source whose note explains the reported deployment of this workflow. A merge, release, package declaration or import alone cannot establish it. No field infers usage. Offline validation checks record structure and anchor syntax; the reviewer verifies the source, its contents and its relevance.

Export order is observation ID then numeric version, with sorted object keys. List order is preserved. The output can be used as input again.
