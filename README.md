# RepoPilot

RepoPilot turns a codebase into an interactive map. It helps you find the important files, understand how modules connect, and estimate what could be affected before you make a change.

I built RepoPilot as a high school coding project to learn more about parsers, dependency graphs, APIs, testing, and React. It uses static analysis, not an AI model, so its results can be traced back to real files and symbols.

## What it can do

- Import a local folder or public GitHub repository
- Map dependencies between files and symbols
- Suggest a reading path through an unfamiliar project
- Highlight possible beginner-friendly contributions
- Show files and tests that may be affected by a change
- Search code and display complexity hotspots
- Export reports as Markdown, JSON, or Mermaid

RepoPilot supports Python, JavaScript, TypeScript, JSX, and TSX with Tree-sitter. It also provides simpler structural extraction for Go, Rust, Java, C, and C++.

## Preview

![RepoPilot overview](docs/screenshots/01_overview.png)

![Interactive architecture map](docs/screenshots/02_architecture_map.png)

<details>
<summary>More screenshots</summary>

![Codebase GPS](docs/screenshots/03_codebase_gps.png)

![Contribution Radar](docs/screenshots/04_contribution_radar.png)

![Change Impact](docs/screenshots/05_change_impact.png)

![Complexity heatmap](docs/screenshots/06_heatmap_light.png)

</details>

## Run it locally

You need Python 3.11 or newer and Node.js 22 or newer.

```bash
git clone https://github.com/sbarrima2-ux/repopilot.git
cd repopilot

npm --prefix frontend install
npm --prefix frontend run build
python3 scripts/sync_frontend.py

python3 -m venv .venv
source .venv/bin/activate
pip install -e "./backend[treesitter,dev]"

repopilot serve --host 127.0.0.1 --port 8420
```

On Windows, activate the environment with `.venv\\Scripts\\activate`. Then open [http://127.0.0.1:8420](http://127.0.0.1:8420).

## Command line example

```bash
repopilot analyze ./examples/taskflow-fullstack --format markdown --output report.md
repopilot analyze https://github.com/owner/repo --format mermaid --output architecture.mmd
```

## How it works

1. RepoPilot reads source files without running the imported project.
2. Language parsers identify imports, symbols, entry points, and basic complexity.
3. A graph engine connects the results.
4. The FastAPI backend sends the graph to the React interface.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full design and [BENCHMARKS.md](BENCHMARKS.md) for measured results and limitations.

## Safety and privacy

RepoPilot is designed to run locally on `127.0.0.1`. It does not require a paid API or send your source code to an AI service. Imported repositories are treated as untrusted data and are analyzed without executing their setup scripts, package scripts, or Git hooks.

Read [SECURITY.md](SECURITY.md) and [PRIVACY.md](PRIVACY.md) before exposing the server beyond your own computer.

## Project status

RepoPilot is an early student project, currently at version 0.1.1. It works, but it may miss unusual imports or framework-specific behavior. Clear bug reports and small contributions are welcome.

- [User guide](docs/USER_GUIDE.md)
- [Developer guide](docs/DEVELOPER_GUIDE.md)
- [Contributing](CONTRIBUTING.md)
- [Roadmap](ROADMAP.md)
- [Changelog](CHANGELOG.md)

## License

MIT, see [LICENSE](LICENSE).
