# Rune dashboard prototype

A throwaway prototype of the OAS "今日大盘" page, built with
[Rune](https://github.com/anomalyco/rune) to compare against the Tauri + React
implementation.

It only renders the page; no backend, no interaction. The point is to measure:

- how much Rust UI code a single page costs
- what the headless render looks like
- build time and binary size

## Run

```sh
cargo run -- --snap target/dashboard.png
```

The debug build includes Rune's headless tooling, so `--snap` renders the page
without opening a window. A visible window opens when `--snap` is omitted.

Rune is pre-release: the dependency is pinned to a `dev` revision, and the
`[patch.crates-io]` list must stay on the same revision.

## CI

`.github/workflows/rune-prototype.yml` builds on `windows-latest` (D3D12 WARP)
and uploads `dashboard.png`.
