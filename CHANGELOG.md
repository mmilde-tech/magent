# Changelog

All notable changes to mAgent are listed here. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [Semantic Versioning](https://semver.org/) (0.x: minor versions may contain breaking changes).

## [Unreleased]

## [0.2.0] — 2026-12-24 — public preview

First public release.

### Changed
- **Licence: mAgent is now licensed under the Apache License 2.0** (previously *Free Use License v1.0*).
  Attribution to M.Milde is kept through the new [NOTICE](NOTICE) file, which redistributors must keep
  (Apache-2.0 §4(d)). The name and logo are not licensed (§6). Source file headers now carry
  `SPDX-License-Identifier: Apache-2.0`.
- README rewritten for non-technical users (what it is, install in 6 steps, how to use it, where to get help);
  the detailed feature list, start flags and sessions moved to [docs/FEATURES.md](docs/FEATURES.md), settings and
  environment variables to [docs/CONFIGURATION.md](docs/CONFIGURATION.md).
- Maintainer plans moved to `docs/dev/` (`STABILIZATION.md`, `NEXT_IMPROVEMENT_PLAN.md`,
  `CLAUDE_CODE_IMPROVEMENT_PLAN.md`, new `V1_LAUNCH_PLAN.md`); the setup guide links the roadmap instead.
- Optional Figma Desktop helpers moved from the repo root to `integrations/figma/`;
  `configure_figma.bat` now takes the opencode-figma folder as an argument instead of a fixed path.
- The live Figma bridge test runs only when `MAGENT_FIGMA_ROOT` points at an opencode-figma clone.
- `config.__version__` added (kept equal to `pyproject.toml` by a test); mAgent Desktop reports it as the core version (it showed `0.1.0` before).

### Added
- `CONTRIBUTING.md` (setup, checks, pull-request rules, DCO sign-off), `SECURITY.md` (private reporting,
  scope), `CODE_OF_CONDUCT.md`, this changelog, issue and pull-request templates.
- [1.0 launch plan](docs/dev/V1_LAUNCH_PLAN.md): packaging (`magent-agent` on PyPI), Windows/macOS
  platform layer, Ollama / OpenAI-compatible / Claude providers, hardware auto-tuning, headless mode.

### Removed
- The `magent-web/` promo-site mirror (the site has its own repository).

## [0.1.x] — 2026

Pre-release development. See the git history and [docs/ROADMAP.md](docs/ROADMAP.md) ("Done") for the
features built in this period.

[Unreleased]: https://github.com/mmilde-tech/magent/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/mmilde-tech/magent/releases/tag/v0.2.0
