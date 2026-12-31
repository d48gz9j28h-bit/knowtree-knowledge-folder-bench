# Provenance and license

## Origin

Everything in this package was written for this task by the author of the package
(`NexusForge-Dev <dev@nexusforge.local>`). No customer project, production data,
personal data, credential or third-party asset is included.

- The seed data in `workspace/src/KnowTree.Web/data/` (`folders.seed.json`,
  `documents.seed.json`, `permissions.seed.json`) is generated from a fixed seed
  (20261231): 320 folders across 5 levels, 1500 documents, 16 permission rules.
  All folder names, document titles, document bodies and roles are invented
  examples.
- Code, page markup, styles, permission model and verifier scripts are original.
- The verifier drives a locally installed headless Chrome through the Chrome
  DevTools Protocol using only the Python 3 standard library. No test payload,
  account or key is fetched from the network.

## Files

| Path | What it is | License |
|---|---|---|
| `workspace/` | Initial .NET 9 + Blazor Server project (buggy baseline) and seed data | MIT |
| `reference_solution/solution.patch` | Reference solution A: parent-pointer validation under the store lock, full recompute of the cached doc counts and permission sources, loop detection/repair | MIT |
| `reference_solution/alt_solution.patch` | Reference solution B: derived-on-read counts/permissions, `SemaphoreSlim` move gate, loop detection/repair | MIT |
| `verifier/` | Verifier, CDP helper, fixtures (cheat and four partial patches), self test, package check, review | MIT |
| `task_description.md` | Task description with three rounds of user feedback, contracts and acceptance criteria | CC0 / MIT |

## License

MIT License. Copyright (c) 2026 NexusForge-Dev.

Permission is hereby granted, free of charge, to any person obtaining a copy of
this software and associated documentation files (the "Software"), to deal in
the Software without restriction, including without limitation the rights to
use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies
of the Software, and to permit persons to whom the Software is furnished to do
so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

The release covers use for AI model training and evaluation and permits
modification.