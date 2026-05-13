# Changelog

All notable changes to this project will be documented in this file. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning follows [SemVer](https://semver.org/).

## [0.1.0] - 2026-05-13

### Added
- Initial scaffold: thin MCP wrapper around DigitalOcean via `pydo`.
- Entity-surface tools with `action` discriminator instead of REST-shaped endpoints:
  - `droplet` — list / read / create
  - `ssh_key` — list / create
  - `project` — list / assign
  - `region` — list
  - `size` — list (optionally filtered by region)
- Separate `*_danger` surfaces for destructive ops (`droplet_danger`, `ssh_key_danger`), gated by MCP elicitation confirmation.
- `uv`-managed Python project (`pyproject.toml`) with `do-mcp` console script entry point.
