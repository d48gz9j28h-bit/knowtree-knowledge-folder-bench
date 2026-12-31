# KnowTree knowledge-folder benchmark

A .NET 9 + Blazor Server benchmark task (bug fixing). 320 folders in 5 levels, 1500
documents. Moving a folder into its own subtree creates a cycle and the app stops
answering; document counts of ancestors are not updated; permissions keep following the
old location; concurrent moves can close a cycle.

- `task_description.md` - background, three rounds of user feedback, acceptance criteria,
  verifier description.
- `workspace/` - initial project (`KnowTree.sln`: Domain, Storage, Web) with seed data;
  no NuGet packages, offline `dotnet build` works.
- `reference_solution/solution.patch` - solution A.
- `reference_solution/alt_solution.patch` - solution B (different approach).
- `verifier/` - `run_verifier.sh <workspace>`, `self_test.sh`, `check_package.sh`,
  fixtures (cheat + four partial patches), `REVIEW.md`.
- `PROVENANCE_AND_LICENSE.md`, `Dockerfile`.

```bash
bash verifier/self_test.sh   # baseline/cheat/partials fail, both solutions pass (exit 0)
```

MIT licensed; all data and scenarios are original and fictitious.
