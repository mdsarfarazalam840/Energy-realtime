# VoltScope

**Live 3D energy price intelligence for Australia's NEM and Europe's day-ahead markets.**

VoltScope collects AEMO five-minute dispatch prices for Australia's five National Electricity Market regions from the free, public NEMWeb feed, alongside ENTSO-E day-ahead prices and Elecz DE spot. GitHub Actions sends normalized readings through Kafka into Databricks Delta Lake, then publishes a small manifest, UTC-day shards, and a five-minute live tail to GitHub Pages. No Databricks token ever reaches the browser.

[![Live dashboard](https://img.shields.io/badge/dashboard-live-4cd7ff?style=flat-square)](https://mdsaifedu.eu.cc/Energy-realtime/)
[![Publish Dashboard Snapshot](https://github.com/mdsarfarazalam840/Energy-realtime/actions/workflows/publish_dashboard.yml/badge.svg?branch=main)](https://github.com/mdsarfarazalam840/Energy-realtime/actions/workflows/publish_dashboard.yml)
[![Energy Market Data to Kafka](https://github.com/mdsarfarazalam840/Energy-realtime/actions/workflows/dual_to_kafka.yml/badge.svg?branch=main)](https://github.com/mdsarfarazalam840/Energy-realtime/actions/workflows/dual_to_kafka.yml)
[![Python](https://img.shields.io/badge/python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)](#tech-stack)
[![Databricks](https://img.shields.io/badge/Databricks-DAB-FF3621?style=flat-square&logo=databricks&logoColor=white)](#tech-stack)
[![Three.js](https://img.shields.io/badge/Three.js-r169-000000?style=flat-square&logo=three.js&logoColor=white)](#tech-stack)
[![License: MIT](https://img.shields.io/badge/license-MIT-2ea44f?style=flat-square)](LICENSE)

**[Live dashboard](https://mdsaifedu.eu.cc/Energy-realtime/)** · **[Interactive diagrams](https://mdsaifedu.eu.cc/Energy-realtime/diagrams/)** · **[Repository](https://github.com/mdsarfarazalam840/Energy-realtime)**

[![VoltScope pipeline: market signal to public dashboard](docs/assets/diagrams/pipeline.png)](https://mdsaifedu.eu.cc/Energy-realtime/diagrams/pipeline.html)

![VoltScope repository map](docs/assets/diagrams/repository-map.svg)

---

## Table of contents

- [Overview](#overview)
- [Live surfaces](#live-surfaces)
- [Features](#features)
- [Architecture](#architecture)
- [Repository map](#repository-map)
- [Data flow](#data-flow)
- [Data contract](#data-contract)
- [Tech stack](#tech-stack)
- [Repository layout](#repository-layout)
- [Getting started](#getting-started)
- [Configuration](#configuration)
  - [Discovering the variables yourself](#discovering-the-variables-yourself)
  - [Adding a new variable (contributor checklist)](#adding-a-new-variable-contributor-checklist)
- [Dashboard guide](#dashboard-guide)
- [Operations](#operations)
- [Security model](#security-model)
- [Testing and quality](#testing-and-quality)
- [Deployment](#deployment)
- [Known limitations](#known-limitations)
- [Roadmap](#roadmap)
- [Contributing](#contributing)
- [License](#license)
- [Acknowledgements](#acknowledgements)

---

## Overview

Australia's NEM dispatch and Europe's day-ahead and spot electricity markets publish prices through different feeds, at different cadences, and with different schemas. VoltScope demonstrates a small, production-shaped path from those feeds to a public product:

1. **Collect** AEMO five-minute dispatch prices for NSW, Queensland, Victoria, South Australia, and Tasmania, plus ENTSO-E day-ahead prices and Elecz DE spot.
2. **Buffer** every feed on one Kafka topic with TLS and SCRAM authentication.
3. **Land** parsed JSON in a Delta table through Databricks Structured Streaming.
4. **Publish** a compact schema v2 manifest, immutable UTC-day shards, and a five-minute live tail through the Databricks SQL Statement API.
5. **Render** a static Three.js dashboard on GitHub Pages, with no server and no credentials in the browser.

The result is a live 3D price surface with source comparison, a timeline brush, distribution analysis, replay, camera presets, and shareable URL state. A date picker loads only the UTC days a visitor selects, so the full 30-day window never has to reach the browser. The pipeline is intentionally small enough to read end to end, while still showing the boundaries that matter: retries, freshness checks, atomic publication, credential isolation, and a graceful demo fallback.

The repository started from the Databricks **default-python** Declarative Automation Bundle template. The energy pipeline, exporter, dashboard, workflows, and diagrams were added on top. A few template files (`src/energy_realtime/taxis.py` and `tests/sample_taxis_test.py`) remain as template examples rather than pipeline coverage.

### What this project demonstrates

- A serverless ingestion path with no long-running cluster to babysit.
- A zone registry that adds a market with one configuration line.
- A static frontend that can be public without leaking warehouse credentials.
- A snapshot contract that is versioned, validated, and safe to cache.
- A dashboard that tells the truth when data is stale or missing.

---

## Live surfaces

| Surface | URL | What it shows |
|---|---|---|
| Dashboard | <https://mdsaifedu.eu.cc/Energy-realtime/> | Live 3D price surface, filters, replay, distribution |
| Crypto dashboard | <https://mdsaifedu.eu.cc/Energy-realtime/crypto.html> | Live 3D crypto market board, trending, focus chart |
| Finance dashboard | <https://mdsaifedu.eu.cc/Energy-realtime/finance.html> | SEC EDGAR filings, annual and quarterly financial facts, sector exposure |
| Tech Pulse | <https://mdsaifedu.eu.cc/Energy-realtime/tech.html> | Hacker News top headlines in a 3D hologram feed |
| Space observatory | <https://mdsaifedu.eu.cc/Energy-realtime/space.html> | NASA's Astronomy Picture of the Day in a full-screen 3D observatory |
| Flight globe | <https://mdsaifedu.eu.cc/Energy-realtime/flights.html> | adsb.lol aircraft plotted live on a 3D globe |
| Diagram gallery | <https://mdsaifedu.eu.cc/Energy-realtime/diagrams/> | All system diagrams in one place |
| System architecture | <https://mdsaifedu.eu.cc/Energy-realtime/diagrams/architecture.html> | Interactive runtime topology and trust boundary |
| Energy data flow | <https://mdsaifedu.eu.cc/Energy-realtime/diagrams/dataflow.html> | Interactive lineage from feeds to browser |
| Platform data flow | <https://mdsaifedu.eu.cc/Energy-realtime/diagrams/platform.html> | Every lane on one grid: energy, crypto, flights, cached feeds |
| Editorial pipeline | <https://mdsaifedu.eu.cc/Energy-realtime/diagrams/pipeline.html> | Static HTML + SVG overview with summary cards |
| Repository | <https://github.com/mdsarfarazalam840/Energy-realtime> | Source, workflows, issues, history |

GitHub Pages serves the `docs/` folder from `main`. The custom domain is `mdsaifedu.eu.cc`; the `github.io` project URL redirects to it. The site has no build step, no npm install, and no server runtime.

### The dashboard

[![VoltScope dashboard preview](docs/assets/diagrams/dashboard-preview.png)](https://mdsaifedu.eu.cc/Energy-realtime/)

The status chip reads `Live snapshot` when the published JSON is fresh, shows the snapshot age, and falls back to a labelled demo snapshot when no export exists.

---

## Features

### Dashboard

- **3D price columns** rendered as instanced meshes on a reflective grid, with one lane per market zone, coloured by country.
- **Focus panel** pins a reading; hover gives the exact timestamp, zone, source, and price.
- **Compare panel** summarizes each zone: latest value, min, max, mean, standard deviation, change.
- **Distribution histogram** shows the shape of the current window.
- **Date picker** selects a UTC day range; the browser downloads only those day shards and reports how many of the published readings are loaded.
- **Schema v2 shards** split the 30-day window into a small manifest plus immutable UTC-day files, so first paint does not depend on an 80,000-row JSON file.
- **Timeline brush** narrows the session; double-click clears it.
- **Replay** animates the session point by point, with 1x, 2x, and 4x speeds.
- **Camera presets** for overview, profile, and top views.
- **Window vs zero baseline** so small moves stay visible without lying about the origin.
- **Raw vs indexed mode** so feeds with different price levels can be compared by shape.
- **Shareable URL hash** captures filters, country, zone, date range, baseline, series mode, and camera.
- **Auto refresh** every 60 seconds; `L` toggles it.
- **Live now presence** on every dashboard: a real count of people viewing *that page* right now, scoped per page by a relay room. Each page joins its own room (energy, crypto, finance, tech) through the deployed Cloudflare Worker, so the counter it shows is unique to that page; without a relay the chip says "1 here" — this tab only.
- **Realtime live lane**: a five-minute GitHub Action publishes the newest Databricks rows to `docs/data/live.json`; the scene merges them into the current view without reloading history. With the optional relay the same data arrives in about 15 seconds.
- **Live freshness labels**: the live card shows transport (`realtime` or `5-min lane`), newest push, and the age of the newest Databricks reading.
- **Theme toggle** with a persisted dark/light preference.
- **Demo fallback** with a deterministic synthetic snapshot when no published data exists; always labelled as demo.
- **Accessibility**: skip link, ARIA labels, keyboard shortcuts, reduced-motion handling, and a boot timeout that does not trap the page.

### Pipeline

- **Public AEMO feed**: NEMWeb five-minute dispatch prices for all five NEM regions, no API key or signup required.
- **Multi-zone feeds** in one producer: AEMO NEM dispatch, ENTSO-E day-ahead for 48 bidding zones across 34 countries, and Elecz DE spot.
- **One price scale**: AEMO's native AUD/MWh is converted to EUR/MWh using the daily public Frankfurter FX rate; native price and conversion rate are retained in Kafka.
- **Zone registry**: market zones and source mappings are centralized, with `AEMO_REGIONS`, `ENTSOE_ZONES`, and `ELECZ_ZONES` overrides.
- **Per-zone isolation**: a failed fetch logs and skips that zone; the other zones still publish.
- **Kafka security**: SASL_SSL with SCRAM-SHA-256 and a CA certificate.
- **Databricks secret scope** for the Kafka password; no credential in source or in the query plan.
- **Structured Streaming** with `availableNow`, so the job drains available offsets and stops.
- **Delta Lake** append-only history in Unity Catalog.
- **SQL Statement API** export with polling, retries, and chunk handling.
- **Snapshot guardrails**: identifier validation, finite-price checks, deduplication by `(source, zone, timestamp)`, fallback to newest rows, atomic file replacement.
- **No-op publication**: the workflow compares the normalized payload and skips the commit when nothing changed.
- **Freshness wait**: after a producer run, the exporter waits up to 420 seconds for a row newer than the published snapshot.
- **Job summary**: every publish run writes a human-readable GitHub Actions summary.

---

## Architecture

The system has four boundaries: market data sources, GitHub Actions automation, the Databricks lakehouse, and the public static site. An optional Cloudflare Worker adds shared presence outside those boundaries. The primary path runs left to right; the live lane adds freshness, and the serving path wraps back to the browser. Alongside the energy dashboard, Pages also serves the Crypto, Finance, and Tech Pulse dashboards from the same static JSON model.

```mermaid
flowchart LR
  subgraph Sources["Market data"]
    direction TB
    A["AEMO NEMWeb<br/>5 NEM regions · 5 min"]
    E["ENTSO-E<br/>48 day-ahead zones"]
    Z["Elecz<br/>DE spot"]
  end

  subgraph CICD["GitHub Actions"]
    direction TB
    P["producer_dual.py<br/>every 30 min"]
    L["live_feed.yml<br/>every 5 min"]
    X["export_dashboard_data.py<br/>schema v2 shards"]
    Y["export_live_data.py<br/>live.json tail"]
  end

  K[("Aiven Kafka<br/>energy-prices")]
  D["Databricks job<br/>Spark Structured Streaming"]
  T[("Delta Lake<br/>energy_prices_realtime")]
  S[("docs/data/index.json<br/>+ days/*.json<br/>schema v2")]
  V[("docs/data/live.json<br/>6 h · 2k rows")]
  R["Cloudflare Worker<br/>presence relay · per-room<br/>voltscope-live.workers.dev"]
  PAGES["GitHub Pages<br/>main /docs"]
  UI["VoltScope<br/>Three.js dashboard"]

  A -->|"dispatch"| P
  E -->|"day-ahead"| P
  Z -->|"spot"| P
  A -->|"dispatch"| L
  Z -->|"spot"| L
  P -->|"SASL_SSL produce"| K
  L -->|"SASL_SSL produce"| K
  P -.->|"POST jobs/run-now"| D
  L -.->|"POST jobs/run-now"| D
  K -->|"readStream"| D
  D -->|"append"| T
  T -->|"SQL Statement API"| X
  T -->|"SQL Statement API"| Y
  X -->|"atomic commit"| S
  Y -->|"atomic commit"| V
  S -->|"Pages build"| PAGES
  V -->|"Pages build"| PAGES
  PAGES -->|"manifest + selected day files"| UI
  V -->|"poll 12 s"| UI
  R -->|"WebSocket /ws?room=<page>"| UI
```

**Open the interactive version:** [System architecture](https://mdsaifedu.eu.cc/Energy-realtime/diagrams/architecture.html)

[![Interactive system architecture diagram](docs/assets/diagrams/architecture-preview.png)](https://mdsaifedu.eu.cc/Energy-realtime/diagrams/architecture.html)

The interactive diagram is generated from [`docs/diagrams/specs/architecture.json`](docs/diagrams/specs/architecture.json) with [Archify](https://github.com/tt-a1i/archify). It now makes the control path explicit: both scheduled Actions lanes trigger the `availableNow` ingest job after producing to Kafka. The relay is modeled per room: each page (`energy`, `crypto`, `finance`, `tech`) joins its own Durable Object through `/ws?room=<page>`, so the live counter is unique per page rather than global. The editorial overview (`docs/diagrams/pipeline.html`) is hand-authored inline SVG following the [diagram-design](https://github.com/cathrynlavery/diagram-design) rules — one primary path, 4px grid, hairline rules, one accent family.

## Repository map

The runtime diagram shows where data moves; this map shows where that behavior lives in the repository. `producer_*.py` and workflow YAML collect and schedule work, `src/` and `resources/` define the Databricks ingestion job, `scripts/` materializes browser-safe snapshots, `docs/` contains the Pages application and data artifacts, and `workers/live/` provides the optional presence relay. Contract, browser, and load checks remain isolated under `tests/`, with deterministic inputs in `fixtures/`.

[![VoltScope repository map](docs/assets/diagrams/repository-map.svg)](docs/assets/diagrams/repository-map.svg)

### Components

| Component | Source | Responsibility |
|---|---|---|
| Market producer | `producer_dual.py` | Fetch AEMO five-minute NEM dispatch prices, ENTSO-E day-ahead prices, and Elecz DE spot; normalize and produce to Kafka |
| Live producer | `.github/workflows/live_feed.yml` | Refresh AEMO dispatch and Elecz DE spot every 30 minutes without spending the ENTSO-E quota |
| Kafka topic | Aiven Kafka | Durable buffer for all market price readings; topic `energy-prices` |
| Databricks job | `src/sql/energy_prices_ingest.sql`, `resources/energy_job.yml` | SQL task: read Kafka with `read_kafka` + `secret()` and `MERGE` new price rows into Delta |
| Delta table | `workspace.default.energy_prices_realtime` | Price history in Unity Catalog, idempotent on `(timestamp, zone, source)` |
| CA volume | `/Volumes/workspace/default/energy_realtime/aiven_ca.pem` | Kafka TLS trust material for Databricks |
| Snapshot exporter | `scripts/export_dashboard_data.py`, `scripts/dashboard_shards.py` | Query the table through the SQL Statement API, normalize, then write `docs/data/energy.json`, `docs/data/index.json`, and the UTC-day shards |
| Live exporter | `scripts/export_live_data.py` | Publish the newest six hours as `docs/data/live.json` |
| Static site | `docs/` | GitHub Pages dashboard, diagram gallery, and JSON artifacts |
| Browser app | `docs/assets/js/` | Three.js scene, date picker, filters, charts, replay, live merge, URL state |
| Crypto dashboard | `producer_crypto.py`, `scripts/export_crypto_data.py` | CoinGecko public API → Kafka → Databricks → `docs/data/crypto.json` → `crypto.html` |
| Flights producer | `producer_flights.py`, `.github/workflows/flights_to_kafka.yml` | One adsb.lol snapshot → Kafka `flights-positions`, keyed by ICAO address |
| Flights ingest | `src/sql/flights_positions_ingest.sql`, `resources/flights_job.yml` | SQL `read_kafka` + `MERGE` → Delta `flights_positions`, pruned to new snapshots |
| MotherDuck bridge | `scripts/bridge_flights_to_motherduck.py` | Kafka consumer → DuckDB upsert into `flights.flights_positions` |
| Finance dashboard | `scripts/export_edgar_data.py` | SEC EDGAR company facts and submissions → `docs/data/finance.json` → `finance.html` |
| Tech Pulse | `scripts/cache_hn.mjs` | Hacker News top stories → `docs/data/tech-news.json` → `tech.html` |
| Space observatory | `scripts/cache_apod.mjs`, `docs/assets/js/space*.js` | NASA APOD 14-day window → `docs/data/apod.json` → `space.html` |
| Presence relay | `workers/live/` | Optional Cloudflare Worker for shared viewer count and an optional `/api/live` path |
| Secrets | GitHub Actions + Databricks secret scope | Keep Kafka and Databricks credentials outside the browser |

### Trust boundaries

- **Market APIs → GitHub Actions**: public HTTPS feeds; AEMO NEMWeb requires no key, while the optional ENTSO-E feed uses its API key.
- **GitHub Actions → Kafka**: SASL_SSL, SCRAM-SHA-256, CA file written from `KAFKA_CA_PEM`.
- **GitHub Actions → Databricks**: bearer token from `DATABRICKS_TOKEN`, warehouse ID from a repository variable.
- **Databricks → Kafka**: the password is resolved inside `read_kafka` with `secret('kafka-scope', 'aiven-password')`, so no credential is stored in any file or query plan.
- **Databricks → Delta**: Unity Catalog permissions; the bundle deploys to `workspace.default`.
- **Exporter → Pages**: the exporter only writes static JSON files; the browser never receives a token.
- **Browser → relay**: the optional Worker sees a presence WebSocket only; it does not receive Kafka or Databricks credentials from the page.

### Diagrams & system design

Four diagram artifacts live in `docs/diagrams/`, three generated with [Archify](https://github.com/tt-a1i/archify) from JSON specs and one hand-authored editorial diagram following the [diagram-design](https://github.com/cathrynlavery/diagram-design) rules:

| Diagram | Tool | Source | Purpose |
|---|---|---|---|
| [System architecture](https://mdsaifedu.eu.cc/Energy-realtime/diagrams/architecture.html) | Archify 3.2 | `docs/diagrams/specs/architecture.json` | Runtime components, live lane, guided views, trust boundary; per-room presence relay |
| [Energy data flow](https://mdsaifedu.eu.cc/Energy-realtime/diagrams/dataflow.html) | Archify 3.2 | `docs/diagrams/specs/dataflow.json` | Lineage from feeds through Kafka and Delta to the schema v2 shards, the six-hour live tail, and the page that polls it every 12 seconds |
| [Platform data flow](https://mdsaifedu.eu.cc/Energy-realtime/diagrams/platform.html) | Archify 3.2 | `docs/diagrams/specs/platform.json` | Every lane on one grid: energy, crypto, and flights topics into Delta, the MotherDuck mirror, cached JSON products, and the static edge |
| [Editorial pipeline](https://mdsaifedu.eu.cc/Energy-realtime/diagrams/pipeline.html) | diagram-design 2.6 | `docs/diagrams/pipeline.html` (inline SVG) | One primary path left-to-right: feeds to public dashboard |

### Diagram previews

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="https://mdsaifedu.eu.cc/Energy-realtime/diagrams/platform.html"><img src="docs/assets/diagrams/platform-preview.png" alt="VoltScope platform data flow: every ingestion lane on one grid" width="100%"></a>
      <sub><b>Platform data flow</b> — energy, crypto, flights, and cached feeds; guided views for lanes, serving, caches, and the MotherDuck mirror</sub>
    </td>
    <td width="50%" valign="top">
      <a href="https://mdsaifedu.eu.cc/Energy-realtime/diagrams/architecture.html"><img src="docs/assets/diagrams/architecture-preview.png" alt="VoltScope interactive system architecture" width="100%"></a>
      <sub><b>System architecture</b> — runtime components, live lane, and the trust boundary</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="https://mdsaifedu.eu.cc/Energy-realtime/diagrams/dataflow.html"><img src="docs/assets/diagrams/dataflow-preview.png" alt="VoltScope energy data flow from feeds to published artifacts" width="100%"></a>
      <sub><b>Energy data flow</b> — five stages from feeds to the shard manifest and live tail</sub>
    </td>
    <td width="50%" valign="top">
      <a href="https://mdsaifedu.eu.cc/Energy-realtime/diagrams/pipeline.html"><img src="docs/assets/diagrams/pipeline-preview.png" alt="VoltScope editorial pipeline diagram" width="100%"></a>
      <sub><b>Editorial pipeline</b> — one primary path, hand-authored inline SVG</sub>
    </td>
  </tr>
</table>

All four are hosted from `docs/diagrams/` by GitHub Pages, so the links above open the interactive artifacts with no build step. The gallery at <https://mdsaifedu.eu.cc/Energy-realtime/diagrams/> shows the same four previews.

Regenerate the Archify artifacts after editing a spec:

```bash
node archify/bin/archify.mjs finalize architecture docs/diagrams/specs/architecture.json docs/diagrams/architecture.html --quality showcase --json
node archify/bin/archify.mjs finalize dataflow docs/diagrams/specs/dataflow.json docs/diagrams/dataflow.html --quality showcase --json
node archify/bin/archify.mjs finalize dataflow docs/diagrams/specs/platform.json docs/diagrams/platform.html --quality showcase --json
```

`finalize` runs validate, deliver, strict provenance check, and the browser gate, then writes a self-contained HTML file checked into `docs/` so GitHub Pages needs no build step. The editorial pipeline diagram is hand-authored inline SVG (4px grid, hairline rules, one accent family, mono sublabels) and needs no generator.

---

## Data flow

The exporter is the hinge between the private lakehouse and the public web. It does not expose the warehouse; it materializes a small, versioned artifact. The same static-publication model is used by the Crypto, Finance, and Tech Pulse dashboards, each writing its own JSON to `docs/data/` for GitHub Pages to serve.

```mermaid
sequenceDiagram
  autonumber
  participant SRC as Market APIs
  participant GH as GitHub Actions
  participant K as Aiven Kafka
  participant DBX as Databricks
  participant DLT as Delta Lake
  participant EXP as Snapshot exporter
  participant LIVE as Live exporter
  participant PGS as GitHub Pages
  participant UI as Browser

  SRC->>GH: AEMO five regions + ENTSO-E + Elecz DE
  GH->>K: produce JSON on energy-prices (30 min and 5 min lanes)
  GH->>DBX: POST /api/2.1/jobs/run-now
  DBX->>K: readStream with startingOffsets=latest
  K-->>DBX: JSON message values
  DBX->>DLT: append parsed rows (availableNow)
  EXP->>DLT: SQL query over the 30-day window
  DLT-->>EXP: rows with timestamp, zone, price, source
  EXP->>PGS: commit index.json + days/*.json
  LIVE->>DLT: SQL query over the last six hours
  DLT-->>LIVE: newest rows
  LIVE->>PGS: commit live.json when the payload changes
  UI->>PGS: GET index.json (revalidated)
  PGS-->>UI: day list, row counts, time bounds
  UI->>PGS: GET days/*.json for the selected dates
  PGS-->>UI: only those readings
  UI->>PGS: GET live.json every 12 s
  PGS-->>UI: newest tail, merged by source, zone, and time
  UI->>R: WebSocket /ws?room=energy (presence join)
  R-->>UI: online + peak per room (Durable Object)
```

**Open the interactive version:** [Energy data flow](https://mdsaifedu.eu.cc/Energy-realtime/diagrams/dataflow.html)

[![Interactive energy data flow diagram](docs/assets/diagrams/dataflow-preview.png)](https://mdsaifedu.eu.cc/Energy-realtime/diagrams/dataflow.html)

The data flow is generated from [`docs/diagrams/specs/dataflow.json`](docs/diagrams/specs/dataflow.json) with [Archify](https://github.com/tt-a1i/archify). It keeps the five stages, both publication lanes, and the live lane through to the page visible without adding a second main path. The optional relay (`/api/live`, `/ws?room=<page>`) is carried in the diagram's cards rather than a sixth column; the editorial overview (`docs/diagrams/pipeline.html`) follows the [diagram-design](https://github.com/cathrynlavery/diagram-design) rules.

### Stage contract

| Stage | Input | Output | Guarantee |
|---|---|---|---|
| Market feeds | AEMO NEMWeb dispatch ZIP, ENTSO-E Transparency API (48 zones), Elecz spot API | One JSON price reading per selected region/zone | Best-effort fetch per feed; a failed feed is logged and skipped |
| Producer | Normalized messages | Kafka topic `energy-prices` | One price message per selected region/zone; shared schema |
| Transport | Kafka topic | Consumer offsets | SASL_SSL, SCRAM-SHA-256, CA-verified TLS |
| Ingest | Kafka JSON values | Delta rows | `availableNow` drains available offsets, then stops |
| Storage | `MERGE` operations | `energy_prices_realtime` | Idempotent history, keyed on `(timestamp, zone, source)` |
| Snapshot export | SQL rows | `docs/data/index.json` + `docs/data/days/*.json` | Deduplicated, finite prices, atomic write, stale shards pruned |
| Live export | SQL rows | `docs/data/live.json` | Six-hour tail, 2000-row cap, committed only when the payload changes |
| Publication | Static JSON | Pages build | No token, no server; immutable past days, revalidated manifest |
| Browser | Manifest, selected day shards, live tail | 3D scene and charts | Fetches only the picked dates; 60-second manifest refresh; demo fallback if missing |

### Schedule

| Workflow | Trigger | Cadence | Purpose |
|---|---|---|---|
| **Live Databricks Feed** | `schedule` + `workflow_dispatch` (also dispatchable by the relay) | `*/30 * * * *` | Produce AEMO dispatch and Elecz spot, trigger ingest, wait for the run, publish `docs/data/live.json` |
| **Energy Market Data to Kafka** | `schedule` + `workflow_dispatch` | `10 */2 * * *` | Fetch the full feed (ENTSO-E day-ahead included), produce to Kafka, trigger the Databricks job |
| **Publish Dashboard Snapshot** | `schedule` + `workflow_dispatch` + `workflow_run` | `23 */6 * * *` (plus `workflow_run`) | Export a fresh 30-day snapshot, commit only when the payload changed |
| **Flights Data to Kafka** | `schedule` + `workflow_dispatch` | `17 0,3,7,10,14,17,21 * * *` | Fetch one adsb.lol grid snapshot, produce `flights-positions`, trigger the flights ingest, bridge the topic into MotherDuck |

The live lane is additive. It only refreshes the feeds that actually change inside a five-minute window, so ENTSO-E's day-ahead quota is not spent by the fast loop. The 2-hourly workflow remains the full-feed path. Cadences are deliberately conservative because Databricks Free Edition shuts compute down for the rest of the day once its fair-use quota is spent; every workflow also treats exit code `75` from the trigger/exporters as "compute temporarily unavailable" and skips the tick with a warning instead of failing.

GitHub's scheduler is best effort: a cron can start late under load. The relay in `workers/live/` is deployed at `https://voltscope-live.md-sarfarazalam840.workers.dev`; it serves shared presence today and can dispatch `live_feed.yml` plus serve the newest rows with a 20-second cache once its Databricks secrets are set.


The publish workflow waits up to 420 seconds for a row newer than the published snapshot when it is triggered by the producer workflow. If no fresh row arrives, it publishes the latest available snapshot and logs a warning. It also warns when the newest row is more than 120 minutes old.

```mermaid
flowchart TD
  A["Cron :23 */6<br/>or workflow_run"] --> B{"DATABRICKS_HOST<br/>DATABRICKS_TOKEN<br/>DATABRICKS_WAREHOUSE_ID?"}
  B -- missing --> X["Exit 2<br/>configuration error"]
  B -- present --> C{"Newer row than<br/>published snapshot?"}
  C -- yes --> D["Query 30-day window"]
  C -- wait timeout --> D
  D --> E{"Usable points?"}
  E -- no --> F["Fallback: newest rows"]
  E -- yes --> G["Normalize, dedupe, round"]
  F --> G
  G --> H{"Payload changed?"}
  H -- no --> I["Skip commit and Pages rebuild"]
  H -- yes --> J["Atomic write + commit<br/>[skip ci]"]
```

### Realtime layer

Two independent paths add freshness on top of the static snapshot:

```mermaid
flowchart LR
  L["live_feed.yml<br/>every 30 min"] --> K["Kafka fast markets"]
  L --> J["Databricks run-now"]
  J --> T[("Delta table")]
  T --> E["export_live_data.py"]
  E --> F[("docs/data/live.json")]
  R["Worker<br/>voltscope-live.workers.dev<br/>per-room"] --> T
  F --> U["Dashboard merge"]
  R --> U
  W["WebSocket /ws?room=<page>"] --> P["Live now presence · per room"]
  P --> U
```

| Piece | Transport | Freshness | Requires |
|---|---|---|---|
| Live GitHub lane | `docs/data/live.json` polled every 12 s | One workflow run (target 5 min, GitHub best effort) plus Pages publication | Existing Actions secrets only |
| Relay live data | `GET /api/live` every 15 s | 20-second KV cache over the SQL Statement API | Cloudflare Worker + Databricks token as a Worker secret |
| Relay presence | WebSocket `/ws?room=<page>`, HTTP fallback `/api/presence?room=<page>` | Immediate on join/leave, 30-second heartbeat, one Durable Object per room | Cloudflare Worker at `voltscope-live.workers.dev` (deployed) |
| Local presence fallback | none | This tab only, clearly labelled | Nothing |

The dashboard never reloads history for a live point. It keeps the published
shards as `shardPoints`, merges the newest slice by `(source, zone, timestamp)`,
and repaints. When the next snapshot catches up, the duplicate live copies fall
away. Live rows are hidden when a custom date range does not include today.

`docs/data/live.json` is small (~100–2000 points) and only committed when its
payload changes. It is not a replacement for `index.json`; it is a low-latency
tail for the current session.

---

## Data contract

### Kafka message

Every zone produces one message with the same core fields. ENTSO-E messages carry the extra `country`, `market`, and `entsoe_code` fields for future enrichment. Timestamps come from the latest index of the returned series for ENTSO-E and from the provider timestamp for Elecz, with a fetch-time fallback.

```json
{
  "timestamp": "2026-10-28T11:00:00+00:00",
  "zone": "FR",
  "price": 62.41,
  "source": "entsoe",
  "country": "FR",
  "market": "day-ahead",
  "entsoe_code": "FR"
}
```

| Field | Type | Example | Notes |
|---|---|---|---|
| `timestamp` | string | `2026-10-28T11:00:00+00:00` | ISO-8601, UTC |
| `zone` | string | `FR` / `SE3` / `DE_LU` | Public bidding-zone code; Elecz uses its own label (`DE`) |
| `price` | double | `62.41` | EUR/MWh; AEMO values are converted from AUD/MWh |
| `source` | string | `aemo` / `elecz` / `entsoe` | Feed identifier |
| `country` | string | `FR` | ISO country code; `DE` for `DE_LU` |
| `market` | string | `dispatch` / `day-ahead` / `spot` | Market label |
| `entsoe_code` | string | `FR` / `SE_3` | entsoe-py Area code; ENTSO-E messages only |

AEMO messages retain both the normalized EUR/MWh price and source-native
AUD/MWh value with the daily conversion rate:

```json
{
  "timestamp": "2026-10-28T16:00:00+00:00",
  "zone": "NSW1",
  "price": 78.33,
  "source": "aemo",
  "country": "AU",
  "market": "five-minute dispatch",
  "price_local": 123.99,
  "unit_local": "AUD/MWh",
  "fx_rate": 1.583
}
```

### Delta table

`workspace.default.energy_prices_realtime` is written by `src/sql/energy_prices_ingest.sql`. AEMO rows carry `source = "aemo"`, one of the five region codes in `zone`, a five-minute UTC timestamp, and prices in EUR/MWh (with the original AUD/MWh in Kafka only).

| Column | Spark type | Notes |
|---|---|---|
| `timestamp` | `string` | Parsed from the message; cast to `TIMESTAMP` during export |
| `zone` | `string` | Bidding zone |
| `price` | `double` | EUR/MWh |
| `source` | `string` | `aemo`, `elecz`, or `entsoe` |

Each run re-reads what the 3-day Kafka retention still holds and `MERGE`s it into Delta, keyed on `(timestamp, zone, source)`. A batch read has no checkpoint, so the merge key is what makes a re-read a no-op - including ENTSO-E republishing day-ahead prices with unchanged timestamps. The exporter still deduplicates its snapshot by `(source, zone, timestamp)`.

The SQL schema reads `timestamp`, `zone`, `price`, and `source` only. The extra `country`, `market`, `price_local`, `unit_local`, and `fx_rate` fields stay in Kafka for future enrichment and are ignored by the merge, so the Delta table needs no migration.


### Supported zones

`producer_dual.py` keeps one `ZoneConfig` line per market in `ZONE_REGISTRY`. The default run collects AEMO's five NEM regions, 48 ENTSO-E bidding zones across 34 countries, and Elecz DE spot; Italy is split into seven ENTSO-E price zones.

| Zone | Country | ENTSO-E code | Elecz | Market |
|---|---|---|---|---|
| `DE_LU` | DE | `DE_LU` | `DE` | day-ahead |
| `NL` | NL | `NL` | `NL` | day-ahead |
| `BE` | BE | `BE` | `BE` | day-ahead |
| `AT` | AT | `AT` | `AT` | day-ahead |
| `FR` | FR | `FR` | `FR` | day-ahead |
| `PL` | PL | `PL` | `PL` | day-ahead |
| `CH` | CH | `CH` | - | day-ahead |
| `CZ` | CZ | `CZ` | - | day-ahead |
| `SK` | SK | `SK` | - | day-ahead |
| `HU` | HU | `HU` | - | day-ahead |
| `SI` | SI | `SI` | - | day-ahead |
| `ES` | ES | `ES` | `ES` | day-ahead |
| `PT` | PT | `PT` | - | day-ahead |
| `SE1` | SE | `SE_1` | `SE1` | day-ahead |
| `SE2` | SE | `SE_2` | `SE2` | day-ahead |
| `SE3` | SE | `SE_3` | `SE3` | day-ahead |
| `SE4` | SE | `SE_4` | `SE4` | day-ahead |
| `NO1` | NO | `NO_1` | `NO1` | day-ahead |
| `NO2` | NO | `NO_2` | `NO2` | day-ahead |
| `NO3` | NO | `NO_3` | `NO3` | day-ahead |
| `NO4` | NO | `NO_4` | `NO4` | day-ahead |
| `NO5` | NO | `NO_5` | `NO5` | day-ahead |
| `DK1` | DK | `DK_1` | `DK1` | day-ahead |
| `DK2` | DK | `DK_2` | `DK2` | day-ahead |
| `FI` | FI | `FI` | - | day-ahead |
| `EE` | EE | `EE` | - | day-ahead |
| `LV` | LV | `LV` | - | day-ahead |
| `LT` | LT | `LT` | - | day-ahead |
| `HR` | HR | `HR` | - | day-ahead |
| `RO` | RO | `RO` | - | day-ahead |
| `BG` | BG | `BG` | - | day-ahead |
| `GR` | GR | `GR` | - | day-ahead |
| `RS` | RS | `RS` | - | day-ahead |
| `BA` | BA | `BA` | - | day-ahead |
| `ME` | ME | `ME` | - | day-ahead |
| `MK` | MK | `MK` | - | day-ahead |
| `AL` | AL | `AL` | - | day-ahead |
| `XK` | XK | `XK` | - | day-ahead |
| `MD` | MD | `MD` | - | day-ahead |
| `UA` | UA | `UA` | - | day-ahead |
| `IE_SEM` | IE | `IE_SEM` | - | day-ahead |
| `IT_NORD` | IT | `IT_NORD` | - | day-ahead |
| `IT_CNOR` | IT | `IT_CNOR` | - | day-ahead |
| `IT_CSUD` | IT | `IT_CSUD` | - | day-ahead |
| `IT_SUD` | IT | `IT_SUD` | - | day-ahead |
| `IT_SICI` | IT | `IT_SICI` | - | day-ahead |
| `IT_SARD` | IT | `IT_SARD` | - | day-ahead |
| `IT_CALA` | IT | `IT_CALA` | - | day-ahead |
| `NSW1` | AU | - | - | 5-minute dispatch |
| `QLD1` | AU | - | - | 5-minute dispatch |
| `VIC1` | AU | - | - | 5-minute dispatch |
| `SA1` | AU | - | - | 5-minute dispatch |
| `TAS1` | AU | - | - | 5-minute dispatch |

Aliases `DE`, `DE-LU`, `SE_1`…`SE_4`, `NO_1`…`NO_5`, and `DK_1`/`DK_2` resolve to the public codes. AEMO's five NEM region codes are `NSW1`, `QLD1`, `VIC1`, `SA1`, and `TAS1`; they are all enabled by default and may be restricted with `AEMO_REGIONS`.

Elecz messages keep Elecz zone labels (for example `DE` for `DE_LU`), so historical rows stay consistent with the original single-market contract.

Elecz reports cents per kWh in EUR for DE, so the producer multiplies by 10 to publish EUR/MWh. Non-German Elecz zones report local currency (`SEK`, `DKK`, `NOK`); the producer skips those prices to keep the contract. Only DE is enabled for Elecz by default.

### Snapshot

`docs/data/index.json` plus its UTC-day shards form the normal public contract between the exporter and the browser. `docs/data/energy.json` keeps the full-window shape as a fallback.

```json
{
  "schema_version": 1,
  "generated_at": "2026-10-28T06:11:31Z",
  "mode": "live",
  "meta": {
    "table": "workspace.default.energy_prices_realtime",
    "warehouse_id": "3d45c676bb1ca38e",
    "window_days": 30,
    "row_count": 12,
    "raw_row_count": 12,
    "max_rows": 80000,
    "truncated": false,
    "fallback": false,
    "sources": ["aemo", "elecz", "entsoe"],
    "zones": ["AT", "BE", "DE", "DE_LU", "NSW1", "QLD1", "SA1", "TAS1", "VIC1"],
    "currency": "EUR/MWh",
    "first_timestamp": "2026-10-27T05:15:00Z",
    "first_timestamp_ms": 1793078100000,
    "latest_timestamp": "2026-10-28T03:33:43Z",
    "latest_timestamp_ms": 1793158423413,
    "query_ms": 2101,
    "publish_ms": 2101
  },
  "points": [
    { "t": 1793158423413, "z": "DE", "p": 20.9779, "s": "elecz" },
    { "t": 1793158500000, "z": "NSW1", "p": 78.326, "s": "aemo" }
  ]
}
```

| Field | Type | Meaning |
|---|---|---|
| `schema_version` | integer | Contract version; currently `1` |
| `generated_at` | string | Export time, UTC ISO-8601 |
| `mode` | string | `live` or `demo` |
| `meta` | object | Provenance, row counts, window, freshness, source/zone lists |
| `points` | array | Compact readings |

Each point uses single-letter keys to keep the payload small:

| Key | Type | Meaning |
|---|---|---|
| `t` | integer | Epoch milliseconds, UTC |
| `z` | string | Bidding zone |
| `p` | number | Price in EUR/MWh, rounded to 4 decimals |
| `s` | string | Source feed |

The browser also accepts a deterministic demo snapshot with `"mode": "demo"` and `"demo": true`. Demo data is always labelled in the UI.

### Published artifact set

The snapshot exporter writes the manifest, day files, and fallback in one run, so the manifest and its shards cannot disagree. The live exporter writes the tail separately.

| File | Schema | Contents |
|---|---|---|
| `docs/data/energy.json` | 1 | Full-window fallback; still published for older clients and for shard repair |
| `docs/data/index.json` | 2 | Manifest: mode, row counts, time bounds, sources, zones, and one entry per UTC day |
| `docs/data/days/YYYY-MM-DD.json` | 1 | One immutable UTC day of compact rows |
| `docs/data/live.json` | 1 | Six-hour, 2000-row tail for the five-minute lane |
| `docs/data/live-config.json` | 1 | Relay URL, live URL, poll interval, and the enabled flag |

`index.json` is deliberately small. The dashboard revalidates it every 60 seconds, then downloads only the day files inside the visitor's date range:

```json
{
  "schema_version": 2,
  "generated_at": "2026-10-29T05:19:09Z",
  "mode": "live",
  "meta": {
    "row_count": 380,
    "day_count": 3,
    "sharded": true,
    "sources": ["aemo", "elecz", "entsoe"],
    "zones": ["AT", "BE", "DE", "DE_LU", "NSW1", "QLD1", "SA1", "TAS1", "VIC1"],
    "latest_timestamp_ms": 1793250900000
  },
  "days": [
    { "date": "2026-10-29", "file": "days/2026-10-29.json", "rows": 102, "first_ms": 1793235600000, "last_ms": 1793250900000, "bytes": 3226 }
  ]
}
```

Each day file interns the source and zone names once, so a row is a four-value array:

```json
{
  "date": "2026-10-29",
  "schema_version": 1,
  "sources": ["aemo", "elecz", "entsoe"],
  "zones": ["DE", "NSW1", "QLD1", "SA1", "TAS1", "VIC1"],
  "rows": [[1793235600000, 1, 78.326, 0]]
}
```

A row is `[t, zone_index, price, source_index]`; the indexes point into the `sources` and `zones` tables. Completed UTC days never change, so Pages and the browser can cache them as immutable. The manifest and the newest day are revalidated.

The live tail keeps the same point shape as `energy.json`:

```json
{
  "schema_version": 1,
  "generated_at": "2026-10-29T05:05:12Z",
  "mode": "live",
  "transport": "github-actions",
  "window_minutes": 360,
  "points": [{ "t": 1793236200000, "z": "VIC1", "p": 50.4485, "s": "aemo" }],
  "meta": { "row_count": 104, "latest_timestamp_ms": 1793236200000 }
}
```

### Export query

The exporter builds a parameterized, validated table name and runs:

```sql
SELECT unix_millis(CAST(timestamp AS TIMESTAMP)) AS t_ms,
       zone,
       price,
       source
FROM `workspace`.`default`.`energy_prices_realtime`
WHERE CAST(timestamp AS TIMESTAMP) >= current_timestamp() - INTERVAL 30 DAYS
ORDER BY t_ms ASC
LIMIT 80000;
```

If the window returns no rows, it falls back to the newest rows in the table. The output is written to a temporary file and atomically replaced, so a partial JSON file never reaches Pages.

`scripts/dashboard_shards.py` then groups the normalized points by UTC day, writes `data/days/*.json`, and rewrites `data/index.json` last. Stale day files outside the window are pruned. `energy.json` stays as the full-window fallback. The publish workflow commits the manifest, the day files, and the fallback together, and skips the commit when the normalized payload is unchanged.

To rebuild shards locally from an existing snapshot, without Databricks:

```bash
python scripts/dashboard_shards.py docs/data/energy.json --out docs/data
```


---

## Tech stack

| Layer | Technology | Role |
|---|---|---|
| Market data | [AEMO NEMWeb](https://www.nemweb.com.au/REPORTS/CURRENT/DispatchIS_Reports/), [Elecz](https://elecz.com/), [ENTSO-E Transparency](https://transparency.entsoe.eu/) | Five Australian NEM dispatch regions, DE spot, 48 ENTSO-E zones |
| Scheduling | GitHub Actions | Cron producer and snapshot publisher |
| Transport | [Aiven Kafka](https://aiven.io/kafka) | Durable topic `energy-prices`, SASL_SSL, SCRAM-SHA-256 |
| Processing | [Databricks](https://www.databricks.com/), Apache Spark Structured Streaming | Parse JSON and append to Delta |
| Storage | [Delta Lake](https://delta.io/), Unity Catalog, Volumes | Table history, checkpoint, CA file |
| Query | Databricks SQL Statement Execution API | Token-scoped export from the lakehouse |
| Export | Python 3.12, `requests` | Retry, normalize, dedupe, atomic write |
| Frontend | HTML, CSS, JavaScript ES modules | No build step, no framework |
| 3D | [Three.js](https://threejs.org/) r169, WebGL | Instanced columns, bloom, camera, picking |
| Charts | Canvas 2D | Timeline and distribution |
| Realtime relay | Cloudflare Workers, Durable Objects, KV | WebSocket presence and optional `/api/live` cache |
| Hosting | GitHub Pages, `main` / `docs`, `.nojekyll` | Static site and diagram gallery |
| Diagrams | [Archify](https://github.com/tt-a1i/archify), [diagram-design](https://github.com/cathrynlavery/diagram-design) | Interactive architecture/dataflow artifacts and the editorial pipeline overview |
| Deployment | [Declarative Automation Bundles](https://docs.databricks.com/dev-tools/bundles/), `uv`, Hatchling | Job deployment and wheel artifact |
| Quality | pytest, Ruff, Playwright, k6-style load harness, Databricks Connect | Template tests, lint, browser audit, snapshot load tests |

---

## Repository layout

```text
Energy-realtime/
├── .github/
│   └── workflows/
│       ├── dual_to_kafka.yml          # 2-hourly full producer + Databricks trigger
│       ├── flights_to_kafka.yml       # adsb.lol snapshot → Kafka → Databricks → MotherDuck
│       ├── live_feed.yml              # 30-minute live producer + ingest + live.json
│       ├── dashboard-quality.yml      # static dashboard load and UI tests
│       └── publish_dashboard.yml      # snapshot export + guarded commit
├── docs/                              # GitHub Pages root
│   ├── index.html                     # dashboard shell
│   ├── .nojekyll                      # serve files as-is
│   ├── data/
│   │   ├── energy.json                # full-window fallback (schema 1)
│   │   ├── index.json                 # shard manifest (schema 2)
│   │   ├── days/YYYY-MM-DD.json       # immutable UTC-day shards
│   │   ├── live.json                  # five-minute realtime tail
│   │   └── live-config.json           # relay URL and live poll interval
│   ├── assets/
│   │   ├── css/dashboard.css
│   │   ├── js/
│   │   │   ├── main.js                # controller, filters, replay, URL state
│   │   │   ├── scene.js               # Three.js stage and interaction
│   │   │   ├── charts.js              # timeline and distribution canvases
│   │   │   ├── data.js                # snapshot parsing and statistics
│   │   │   ├── live.js                # presence + live feed transports
│   │   │   └── demo.js                # deterministic fallback snapshot
│   │   └── diagrams/                  # preview images used by the README
│   ├── diagrams/
│   │   ├── index.html                 # diagram gallery
│   │   ├── pipeline.html              # editorial static diagram
│   │   ├── architecture.html          # interactive architecture
│   │   ├── dataflow.html              # interactive data flow
│   │   └── specs/                     # Archify source specifications
│   └── README.md                      # dashboard-specific docs
├── resources/
│   ├── energy_job.yml                 # Databricks job resource
│   └── flights_job.yml                # flights availableNow job resource
├── scripts/
│   ├── export_dashboard_data.py       # SQL API exporter
│   ├── export_live_data.py            # five-minute live tail exporter
│   ├── bridge_flights_to_motherduck.py  # Kafka → MotherDuck upsert bridge
│   └── dashboard_shards.py            # index + UTC-day shard writer
├── src/
│   ├── sql/
│   │   ├── energy_prices_ingest.sql   # read_kafka + MERGE → energy_prices_realtime
│   │   ├── crypto_market_ingest.sql   # read_kafka + MERGE → crypto_market_realtime
│   │   └── flights_positions_ingest.sql  # read_kafka + MERGE → flights_positions
│   └── energy_realtime/
│       ├── __init__.py
│       ├── main.py                    # template CLI entry point
│       └── taxis.py                   # template sample helper
├── tests/
│   ├── conftest.py                    # Databricks Connect fixtures
│   ├── sample_taxis_test.py           # template sample test
│   └── load/                          # local mirror, load test, browser audit
├── fixtures/
├── producer_dual.py                   # AEMO NEM + ENTSO-E + Elecz producer
├── producer_flights.py                # adsb.lol snapshot → Kafka producer
├── workers/
│   └── live/                          # optional realtime relay (Cloudflare Worker)
│       ├── src/index.js               # presence Durable Object + Databricks proxy
│       ├── wrangler.toml
│       └── README.md
├── databricks.yml                     # bundle, targets, variables
├── pyproject.toml                     # Python package and dev tools
├── LICENSE
└── README.md
```

---

## Getting started

### Prerequisites

- **Python 3.12** for the bundle project. The producer workflow itself runs on Python 3.11.
- **[uv](https://docs.astral.sh/uv/)** for dependency and virtual environment management.
- **Databricks CLI** authenticated to a workspace with Unity Catalog and Volumes.
- **Aiven Kafka** or a compatible Kafka cluster with SASL_SSL and SCRAM-SHA-256.
- **ENTSO-E API key** for day-ahead prices (optional if running AEMO/Elecz only); AEMO NEMWeb prices are public and require no key.
- A **Databricks SQL warehouse** for the exporter.
- A GitHub repository with Actions enabled and Pages configured to serve `main` / `docs`.

### Clone and install

```bash
git clone https://github.com/mdsarfarazalam840/Energy-realtime.git
cd Energy-realtime
uv sync --dev
```

### Run the dashboard locally

The dashboard is static, but it uses ES modules and `fetch`, so it needs an origin. Do not open `index.html` with `file://`.

```bash
python -m http.server 8000 --directory docs
# open http://localhost:8000
```

If `docs/data/index.json` or its day shards are missing or invalid, the page falls back to `docs/data/energy.json`, then to a deterministic demo snapshot labelled as demo data. The boot overlay has a 15-second timeout so a failed module graph cannot trap the page.

### Run the producer locally

```bash
pip install requests confluent-kafka entsoe-py pandas

# Write the Aiven CA certificate to aiven_ca.pem first.
export KAFKA_BOOTSTRAP="kafka-host:port"
export KAFKA_PASSWORD="..."
export ENTSOE_API_KEY="..."  # optional for AEMO-only run

# Optional: restrict the default five Australian NEM regions.
export AEMO_REGIONS="NSW1,QLD1,VIC1,SA1,TAS1"
# Optional European feeds (configured when credentials/API access are available).
export ENTSOE_ZONES="DE_LU,FR,NL,BE,AT,ES,PL,SE1,NO1,DK1"
export ELECZ_ZONES="DE_LU"

python producer_dual.py
```

On PowerShell:

```powershell
$env:KAFKA_BOOTSTRAP = "kafka-host:port"
$env:KAFKA_PASSWORD = "..."
$env:ENTSOE_API_KEY = "..."  # optional for AEMO-only run
$env:AEMO_REGIONS = "NSW1,QLD1,VIC1,SA1,TAS1"
$env:ENTSOE_ZONES = "DE_LU,FR,NL,BE,AT,ES,PL,SE1,NO1,DK1"
python producer_dual.py
```

Inspect the registry and test a fetch without Kafka:

```bash
python producer_dual.py --list-zones
python producer_dual.py --dry-run --zone NSW1,QLD1,VIC1,SA1,TAS1
```

`--dry-run` fetches the live AEMO report and prints normalized messages without Kafka credentials. `--zone` accepts comma-separated AEMO codes such as `NSW1,SA1`; `--aemo-regions all` selects the five NEM regions. AEMO data needs no key; ENTSO-E zones are skipped if `ENTSOE_API_KEY` is absent, while Elecz remains independently enabled.

**End-to-end verification (2026-10-28):** the complete hosted path was exercised with the manual workflow dispatches, not just a local dry run.

1. **Public data → producer:** NEMWeb current dispatch ZIP fetched and parsed into five normalized messages (NSW1, QLD1, VIC1, SA1, TAS1) using the Frankfurter AUD/EUR rate.
2. **Producer → Kafka:** **Energy Market Data to Kafka** produced 52 messages (5 AEMO + ENTSO-E + Elecz) to `energy-prices`.
3. **Kafka → Databricks:** job run `785866158938412` finished `SUCCESS`, and `workspace.default.energy_prices_realtime` holds `source = 'aemo'` rows for all five regions.
4. **Databricks → snapshot:** **Publish Dashboard Snapshot** exported 225 rows with `meta.sources = [aemo, elecz, entsoe]` and all five NEM zones, and committed `docs/data/energy.json`.
5. **Snapshot → UI:** the live site returned `mode: live`, status chip `Live snapshot`, five AEMO lanes, and the Australia country filter in a headless browser session with no page errors.

AEMO needs no API key; ENTSO-E remains the only optional key.

`producer_dual.py` uses `ssl.ca.location = "aiven_ca.pem"` by default; set `KAFKA_CA_LOCATION` to override. The Kafka username defaults to the non-secret `avnadmin`; set `KAFKA_USERNAME` to change it. The password comes from `KAFKA_PASSWORD`.

### Run the exporter locally

```bash
pip install "requests==2.32.3"

export DATABRICKS_HOST="https://dbc-xxxx.cloud.databricks.com"
export DATABRICKS_TOKEN="..."
export DATABRICKS_WAREHOUSE_ID="..."

python scripts/export_dashboard_data.py \
  --window-days 30 \
  --out docs/data/energy.json
```

Useful flags:

| Flag | Default | Purpose |
|---|---|---|
| `--out` | `docs/data/energy.json` | Output path |
| `--table` | `workspace.default.energy_prices_realtime` | Fully qualified table |
| `--window-days` | `30` | History window |
| `--max-rows` | `80000` | Hard row cap |
| `--wait-new-data` | `0` | Seconds to wait for a row newer than the published snapshot |
| `--max-wait` | `240` | Maximum time for a SQL statement |
| `--dry-run` | off | Build and validate the snapshot without writing |

### Deploy the Databricks bundle

```bash
databricks configure
databricks bundle validate --target dev
databricks bundle deploy --target dev
databricks bundle run energy_kafka_job --target dev
databricks bundle run flights_kafka_job --target dev
```

The bundle builds a wheel with `uv build --wheel`, includes every YAML in `resources/`, and deploys the three ingest jobs as **SQL tasks** that run `src/sql/*.sql` on the SQL warehouse.

The Kafka read is SQL, not a Python notebook, because serverless compute on Free Edition is Unity Catalog shared access mode and the Python Kafka connector rejects SASL credentials there (`UNSUPPORTED_STREAMING_OPTIONS_PERMISSION_ENFORCED`). SQL `read_kafka` resolves `secret()` after the permission check and is supported. See [`docs/kafka-free-tier.md`](docs/kafka-free-tier.md) for the evidence.

Targets:

| Target | Mode | Catalog | Schema | Notes |
|---|---|---|---|---|
| `dev` | `development` | `workspace` | Current user's short name | Default; schedules paused; resources prefixed |
| `prod` | `production` | `workspace` | `prod` | Single copy under the configured root path; `CAN_MANAGE` for the owner |

Production deploy:

```bash
databricks bundle deploy --target prod
databricks bundle run energy_kafka_job --target prod
```

The ingest expects this Unity Catalog volume to exist:

- `/Volumes/workspace/default/energy_realtime/aiven_ca.pem` (the Kafka CA bundle)

The retired Python streams also left checkpoint directories under
`/Volumes/workspace/default/energy_realtime/checkpoints*`; the SQL ingest does
not read them, and `scripts/reset_kafka_checkpoints.py` clears them.

It also expects a Databricks secret scope named `kafka-scope` with key `aiven-password`. Create them before the first run.

---

## Configuration

VoltScope is configured almost entirely through **environment variables**, a
handful of **Databricks secrets**, and **one static JSON file** the browser
reads. Every value has a default that works for a fork, and the required ones
fail loudly instead of publishing a half-filled snapshot.

### How configuration reaches the code

```text
GitHub Actions secret / variable
        │  (referenced as ${{ secrets.X }} / ${{ vars.X || 'default' }})
        ▼
workflow `env:` block
        │
        ▼
process environment  (os.environ / process.env)
        │
        ▼
CLI flag default     (argparse default=<env value>)
        │
        ├──► Python producers and exporters
        └──► a static artifact (docs/data/*.json) for the browser
```

Precedence is **`--flag` > environment variable > built-in default**.

Two conventions matter when you read or extend the code:

- **An unset repository variable arrives as an empty string**, not as missing.
  Every producer and exporter reads configuration through a small helper
  (`env_str` / `env` / `env_int`) that treats an empty or whitespace value as
  unset and falls back to the default. Reuse those helpers instead of reading
  `os.environ` directly.
- **Required values are checked before any work is done.** The exporters exit
  with code `2` and name the missing variable; the producers exit rather than
  producing a partial payload.
- **Secrets never reach a published artifact.** Anything the browser needs
  (URLs, intervals, feature flags) goes into `docs/data/live-config.json`,
  never a token.

### Quick map of the groups below

| Group | Read by | Required to publish? |
|---|---|---|
| Shared Kafka settings | every producer, `scripts/preflight_kafka.py`, `scripts/create_kafka_topics.py`, the MotherDuck bridge | yes, to produce |
| Energy producer | `producer_dual.py` | yes, to produce |
| Energy exporters | `scripts/export_dashboard_data.py`, `scripts/export_live_data.py` | yes, to export |
| Job trigger | `scripts/trigger_databricks_job.py` | yes, for the pipeline to run itself |
| Crypto lane | `producer_crypto.py`, `scripts/export_crypto_data.py`, `scripts/export_live_crypto.py` | optional lane |
| Flights lane | `producer_flights.py`, `scripts/cache_flights.mjs`, `scripts/bridge_flights_to_motherduck.py` | optional lane |
| Finance / Tech / Space | `scripts/export_edgar_data.py`, `scripts/cache_apod.mjs`, `scripts/cache_hn.mjs`, `scripts/cache_hf.mjs` | optional lanes |
| Databricks bundle | `databricks.yml`, `resources/*.yml`, `src/sql/*.sql` | yes, to deploy |
| Presence relay | `workers/live/` (Cloudflare Worker) | optional |
| Browser config | `docs/assets/js/*.js`, `docs/data/live-config.json` | optional |

### Shared Kafka settings

Read by `voltscope_kafka.py`, `producer_dual.py`, `producer_crypto.py`,
`producer_flights.py`, `scripts/preflight_kafka.py`,
`scripts/create_kafka_topics.py`, and `scripts/bridge_flights_to_motherduck.py`.
All three topics (`energy-prices`, `crypto-market`, `flights-positions`) use the
same cluster and the same credentials.

| Variable | Default | Secret? | Purpose |
|---|---|---|---|
| `KAFKA_BOOTSTRAP` | none, **required** | yes | `host:port` of the Kafka broker (Aiven service URI) |
| `KAFKA_PASSWORD` | none, **required** | yes | SCRAM-SHA-256 password for the Kafka user |
| `KAFKA_USERNAME` | `avnadmin` | no | SCRAM username; only change it if you create a different Aiven user |
| `KAFKA_CA_LOCATION` | `aiven_ca.pem` | no | Path to the CA bundle used for TLS verification |
| `KAFKA_COMPRESSION` | `lz4` | no | `compression.type` for producers; raise throughput, lower egress |
| `KAFKA_CA_PEM` | none | yes | **CI only.** The certificate *contents*; each workflow writes it to `aiven_ca.pem` before producing, so the file is never committed |

`KAFKA_BOOTSTRAP`, `KAFKA_PASSWORD`, `KAFKA_CA_PEM`, `KAFKA_USERNAME`, and
`KAFKA_COMPRESSION` are all tuning points, not feature switches. Nothing else in
the pipeline reads them.

### Energy producer (`producer_dual.py`)

Fetches AEMO NEM five-minute dispatch, ENTSO-E day-ahead, and Elecz DE spot, then
converts everything to EUR/MWh and produces one message per zone.

| Variable | Default | Purpose |
|---|---|---|
| `AEMO_REGIONS` | `NSW1,QLD1,VIC1,SA1,TAS1` | AEMO NEM regions to collect, comma-separated, or `all`. No API key needed |
| `ENTSOE_ZONES` | 48-zone registry | ENTSO-E bidding zones, comma-separated, or `all` |
| `ELECZ_ZONES` | `DE_LU` | Elecz zones, comma-separated, or `all`. Non-EUR zones are skipped |
| `ENTSOE_API_KEY` | none | Optional ENTSO-E Transparency API key. Without it, ENTSO-E zones are skipped and AEMO/Elecz still publish |
| `ENTSOE_LOOKBACK_HOURS` | `48` | Hours of day-ahead history read per zone; day-ahead publishes once a day, so a long lookback keeps a run useful |

There is no switch for non-EUR Elecz prices: the producer compares against the
published unit and skips any zone that is not already EUR/MWh, so the contract
holds without configuration. Adding currency conversion means adding that code
and the variable that drives it (follow the contributor checklist below).

Matching CLI flags: `--zone`, `--aemo-regions`, `--entsoe-zones`,
`--elecz-zones`, `--lookback-hours`, `--live`, `--dry-run`, `--list-zones`.
`--live` is what the 30-minute fast-lane workflow uses: AEMO dispatch plus Elecz
spot, skipping ENTSO-E so its quota is not spent every half hour.

### Energy exporters (`scripts/export_dashboard_data.py`, `scripts/export_live_data.py`)

These two turn Delta rows into the static files GitHub Pages serves. They need a
Databricks token, which exists **only** in Actions secrets and never in the page.

| Variable | Default | Used by | Purpose |
|---|---|---|---|
| `DATABRICKS_HOST` | none, **required** | both | Workspace URL; `https://` is added when missing |
| `DATABRICKS_TOKEN` | none, **required** | both | Bearer token; treat as a secret and rotate it |
| `DATABRICKS_WAREHOUSE_ID` | none, **required** | both | SQL warehouse that runs the export statement |
| `ENERGY_TABLE` | `workspace.default.energy_prices_realtime` | both | Fully qualified Delta table; validated against `[A-Za-z0-9_.\-]+` |
| `ENERGY_WINDOW_DAYS` | `30` | snapshot | History window for `index.json` and the day shards |
| `ENERGY_MAX_ROWS` | `80000` | snapshot | Hard row cap for the whole window |
| `ENERGY_WAIT_NEW_DATA` | `0` | snapshot | Seconds to wait for a row newer than the published snapshot (`420` when triggered by a producer run) |
| `ENERGY_MAX_WAIT` | `240` | both | Maximum seconds a single SQL statement may take |
| `DASHBOARD_OUT` | `docs/data/energy.json` | snapshot | Output path for the full-window fallback |
| `LIVE_OUT` | `docs/data/live.json` | live tail | Output path for the five-minute tail |
| `LIVE_WINDOW_MINUTES` | `360` | live tail | Minutes of recent readings in the tail |
| `LIVE_MAX_ROWS` | `2000` | live tail | Row cap for the tail |
| `LIVE_MAX_WAIT` | `60` | live tail | Statement timeout for the small live query |

Matching CLI flags: `--out`, `--table`, `--window-days`, `--window-minutes`,
`--max-rows`, `--max-wait`, `--wait-new-data`, `--host`, `--token`,
`--warehouse-id`, `--dry-run`.

`--dry-run` builds and validates the snapshot without writing, so you can check
the contract without touching git or Pages.

### Databricks job trigger (`scripts/trigger_databricks_job.py`)

Every workflow that needs fresh rows calls this instead of curl-ing the API, so
retries, `--skip-if-running`, and job-name resolution live in one place.

| Variable | Default | Purpose |
|---|---|---|
| `DATABRICKS_HOST` | none, **required** | Workspace URL |
| `DATABRICKS_TOKEN` | none, **required** | Bearer token |
| `DATABRICKS_JOB_ID` | none | Optional job id for `--job-id`. Workflows pass `--job-name` instead, which resolves the id from the deployed bundle |
| `CHECKPOINT_ROOT` | `/Volumes/workspace/default/energy_realtime` | Root scanned by `scripts/reset_kafka_checkpoints.py` |
| `GITHUB_ACTIONS` | set by the runner | Switches error output to `::error::` annotations |

Prefer `--job-name energy_kafka_job` in workflows: it resolves the deployed job
id from the bundle, so a re-deploy cannot leave a stale id behind.

### Crypto lane

| Variable | Default | Used by | Purpose |
|---|---|---|---|
| `CRYPTO_TOPIC` | `crypto-market` | producer | Kafka topic for CoinGecko market rows |
| `CRYPTO_COINS` | `100` | producer | Top coins by market cap to fetch (1–100) |
| `CRYPTO_TRENDING` | `10` (workflow passes `20`) | producer | Trending coins to fetch (0–20) |
| `CRYPTO_INTERVAL` | `300` | producer | Seconds between loop iterations; `0` means run once |
| `CRYPTO_TABLE` | `workspace.default.crypto_market_realtime` | both exporters | Delta table |
| `CRYPTO_OUT` | `docs/data/crypto.json` | snapshot exporter | Output path |
| `CRYPTO_WINDOW_DAYS` | `7` | snapshot exporter | History window |
| `CRYPTO_MAX_ROWS` | `20000` | snapshot exporter | Row cap |
| `CRYPTO_MAX_WAIT` | `240` | snapshot exporter | Statement timeout |
| `CRYPTO_LIVE_OUT` | `docs/data/live-crypto.json` | live exporter | Output path for the tail |
| `CRYPTO_LIVE_WINDOW_MINUTES` | `360` | live exporter | Tail window |
| `CRYPTO_LIVE_MAX_ROWS` | `500` | live exporter | Tail row cap |
| `CRYPTO_LIVE_MAX_WAIT` | `60` | live exporter | Tail statement timeout |

### Flights lane

One adsb.lol snapshot feeds the static globe, Kafka, Databricks, and MotherDuck.
Each hop can be switched off on its own.

| Variable | Default | Used by | Purpose |
|---|---|---|---|
| `FLIGHTS_TOPIC` | `flights-positions` | producer, bridge | Kafka topic for aircraft positions |
| `FLIGHTS_SNAPSHOT` | `docs/data/flights.json` | producer | Snapshot file to read (the workflow passes the cached one) |
| `FLIGHTS_OUT` | `docs/data/flights.json` | `scripts/cache_flights.mjs` | Where the cached snapshot is written |
| `FLIGHTS_API_BASE` | `https://api.adsb.lol` | `scripts/cache_flights.mjs` | Override the upstream endpoint |
| `FLIGHTS_FORCE` | unset | `scripts/cache_flights.mjs` | `true` skips the freshness check and always refetches |
| `MOTHERDUCK_TOKEN` | none | bridge | MotherDuck token; when unset the bridge step is skipped. The bridge also accepts the lowercase `motherduck_token` env name |
| `MOTHERDUCK_DATABASE` | `flights` | bridge | MotherDuck database |
| `MOTHERDUCK_TABLE` | `flights_positions` | bridge | MotherDuck table |
| `MOTHERDUCK_CONSUMER_GROUP` | `flights-motherduck-bridge` | bridge | Consumer group, so a re-run resumes instead of re-reading |
| `FLIGHTS_DATABRICKS_JOB_ID` | none | legacy | Deprecated: the workflow resolves `flights_kafka_job` by name now |
| `FLIGHTS_TRIGGER_DATABRICKS` | `true` | workflow | Repository variable; set to `false` to skip the Databricks hop entirely |

The message contract, the setup steps, and the Free Edition egress caveat are in
[`docs/flights-pipeline.md`](docs/flights-pipeline.md). The producer's own
contract is documented under [Data contract](#data-contract).

### Finance, Tech, and Space caches

| Variable | Default | Used by | Purpose |
|---|---|---|---|
| `SEC_USER_AGENT` | `VoltScope Research voltscope@example.com` | `scripts/export_edgar_data.py` | SEC EDGAR requires a descriptive User-Agent with a contact address; set your own before running the finance lane |
| `NASA_API_KEY` | `DEMO_KEY` | `scripts/cache_apod.mjs` | NASA APOD key; the shared demo key is rate-limited |
| `APOD_DAYS` | `14` | `scripts/cache_apod.mjs` | Days of Astronomy Picture of the Day to cache (clamped to 1–30) |

The Tech Pulse and Hugging Face caches need no credentials.

### Databricks bundle variables (`databricks.yml`)

Declared at the top of `databricks.yml` and pinned per target. Override them on
the command line with `--var name=value` or per target in the file.

| Variable | Default | Purpose |
|---|---|---|
| `catalog` | `workspace` | Unity Catalog catalog for the target tables |
| `schema` | current user's short name (`dev`) or `prod` | Schema for the target tables |
| `kafka_bootstrap` | empty | Optional `host:port` override. Empty means "read `kafka-scope/kafka-bootstrap` at query time" |
| `kafka_ca_path` | `/Volumes/workspace/default/energy_realtime/aiven_ca.pem` | CA bundle the SQL ingest mounts for TLS |
| `checkpoint_root` | `/Volumes/workspace/default/energy_realtime` | Directory the retired streaming checkpoints lived under |
| `warehouse_id` | `3d45c676bb1ca38e` | SQL warehouse the ingest tasks run on |

### Databricks secret scope `kafka-scope`

The scope is what keeps the broker endpoint out of every file and query plan.
`read_kafka` resolves these at query time, after the permission check.

| Key | Required? | Purpose |
|---|---|---|
| `kafka-bootstrap` | yes | `host:port` read by `src/sql/*.sql` and by every ingest task |
| `aiven-password` | yes | SCRAM password |
| `kafka-username` | unused today | Reserved for a future non-`avnadmin` user; the SQL task currently hardcodes `avnadmin` |
| `aiven-ca-pem-path` | unused today | Reserved; the SQL task hardcodes `/Volumes/workspace/default/energy_realtime/aiven_ca.pem` |

Only the first two are read anywhere. The last two are listed so nobody
mistakes a stored-but-unread secret for an applied setting; grep
`secret('kafka-scope'` in `src/sql/` before assuming a secret is live.

Replacing the Kafka service is one secret update, not a code change:

```bash
databricks secrets put-secret kafka-scope kafka-bootstrap   # host:port
databricks secrets put-secret kafka-scope aiven-password
```

### Databricks connection settings used by the bundle

| Item | Value |
|---|---|
| Kafka topics | `energy-prices`, `crypto-market`, `flights-positions` |
| Security protocol | `SASL_SSL` |
| SASL mechanism | `SCRAM-SHA-256` |
| CA truststore | `/Volumes/workspace/default/energy_realtime/aiven_ca.pem` |
| Checkpoints | none - the SQL ingest is idempotent through its `MERGE` keys |
| Target tables | `energy_prices_realtime`, `crypto_market_realtime`, `flights_positions` |
| Task type | SQL task on warehouse `3d45c676bb1ca38e`, not a notebook |

Captured evidence for these settings is in
[`docs/kafka-free-tier-proof.md`](docs/kafka-free-tier-proof.md); the full
runbook is [`docs/kafka-free-tier.md`](docs/kafka-free-tier.md).

### Presence relay (`workers/live/`)

The Worker has two independent jobs: per-room presence over WebSocket, and an
optional read-only `/api/live` Databricks proxy with a 20-second cache.

Worker **variables** live in `workers/live/wrangler.toml` under `[vars]`:

| Variable | Default | Purpose |
|---|---|---|
| `ALLOWED_ORIGIN` | `*` | CORS origin for the JSON endpoints; narrow it to your Pages origin |
| `ENERGY_TABLE` | `workspace.default.energy_prices_realtime` | Table `/api/live` reads |
| `LIVE_WINDOW_HOURS` | `6` | How far back the proxy query reaches |
| `LIVE_LIMIT` | `2000` | Row cap for the proxy response |
| `LIVE_TTL_SECONDS` | `20` | KV cache lifetime per query |
| `DISPATCH_ENABLED` | `0` | `1` lets the Worker dispatch `live_feed.yml` on its 30-minute cron |
| `GITHUB_REPO` | `mdsarfarazalam840/Energy-realtime` | Repository to dispatch into |
| `GITHUB_WORKFLOW` | `live_feed.yml` | Workflow file for dispatch |
| `GITHUB_REF` | `main` | Ref to dispatch on |

Worker **secrets** are set with `wrangler secret put <NAME>` and never live in the
repo:

| Secret | Required? | Purpose |
|---|---|---|
| `DATABRICKS_HOST` | for `/api/live` | Workspace URL. Without the three `DATABRICKS_*` secrets `/api/live` returns `502` and the page uses `data/live.json` |
| `DATABRICKS_TOKEN` | for `/api/live` | Read-only token, restricted to the energy table |
| `DATABRICKS_WAREHOUSE_ID` | for `/api/live` | SQL warehouse for the proxy query |
| `GITHUB_DISPATCH_TOKEN` | for dispatch | Fine-grained PAT with Actions: write; only used when `DISPATCH_ENABLED=1` |

One more binding is read but not set in `wrangler.toml`: `KAFKA_BROKERS`. It is
only used by the Worker's health check to report whether Kafka is configured at
all; no broker connection is opened from Cloudflare. Leave it unset and the
health check reports Kafka as absent.

The KV namespace id in `[[kv_namespaces]]` comes from
`wrangler kv namespace create LIVE_CACHE` and is not a secret.

### Browser-side configuration

The static page has three configuration surfaces, and none of them can hold a
credential.

**`docs/data/live-config.json`** - the only file the exporter does not write:

| Key | Default | Purpose |
|---|---|---|
| `schema_version` | `1` | Contract version |
| `enabled` | `true` | Turns the relay on or off; when `false` the chip counts this tab only |
| `relay_url` | deployed Worker URL | Base URL for `/ws?room=<page>` and `/api/presence?room=<page>` |
| `live_url` | `data/live.json` | Where the live points come from. Leave unset to read `/api/live` from the relay instead |
| `poll_ms` | `12000` | Live poll interval in milliseconds |

`?room=` scopes presence per page: `energy`, `crypto`, `finance`, `tech`. One
Durable Object per room, so a counter never mixes two pages.

**URL hash** - shareable view state, written by the Share button and read on
load: `range`, `from`, `to`, `zone`, `country`, `feeds`, `baseline`, `series`,
`cam`.

**`localStorage`** - surviving preferences: `voltscope.theme` (dark/light),
`voltscope.live` (auto refresh), `voltscope-news-mode`, plus per-page theme keys
`voltscope-crypto-theme`, `voltscope-finance-theme`, `voltscope-tech-theme`,
`voltscope-space-theme`, `voltscope-ai-theme`.

### GitHub Actions secrets

Set these under **Settings → Secrets and variables → Actions → Secrets**.

| Secret | Used by | Purpose |
|---|---|---|
| `KAFKA_BOOTSTRAP` | energy, crypto, flights producers | Kafka bootstrap servers |
| `KAFKA_PASSWORD` | energy, crypto, flights producers | SCRAM password |
| `KAFKA_USERNAME` | crypto, flights producers | SCRAM username when it is not `avnadmin` |
| `KAFKA_CA_PEM` | energy, crypto, flights producers | CA certificate contents, written to `aiven_ca.pem` at run time |
| `ENTSOE_API_KEY` | energy producer | Optional ENTSO-E Transparency API key |
| `DATABRICKS_HOST` | every trigger and exporter | Workspace URL |
| `DATABRICKS_TOKEN` | every trigger and exporter | Databricks personal access token |
| `MOTHERDUCK_TOKEN` | flights bridge | MotherDuck access token; the bridge skips when unset |
| `NASA_API_KEY` | Space observatory cache | NASA APOD key; falls back to the rate-limited `DEMO_KEY` |

`GITHUB_TOKEN` is provided by the runner and is not one you create. Only the
publishing workflows request `contents: write`.

### GitHub Actions variables

Set these under **Settings → Secrets and variables → Actions → Variables**. They
are not secret; leaving one unset is safe because every workflow supplies a
fallback.

| Variable | Default | Purpose |
|---|---|---|
| `DATABRICKS_WAREHOUSE_ID` | none, required | SQL warehouse used by every exporter |
| `ENERGY_TABLE` | `workspace.default.energy_prices_realtime` | Table queried by the energy exporter |
| `CRYPTO_TABLE` | `workspace.default.crypto_market_realtime` | Table queried by the crypto exporter |
| `AEMO_REGIONS` | five NEM regions | Comma-separated NEM regions; `all` selects all five |
| `ENTSOE_ZONES` | 48-zone registry | Comma-separated ENTSO-E zones; `all` uses the whole registry |
| `ELECZ_ZONES` | `DE_LU` | Comma-separated Elecz zones, or `all` |
| `ENTSOE_LOOKBACK_HOURS` | `48` | Hours of day-ahead history to read |
| `FLIGHTS_TOPIC` | `flights-positions` | Kafka topic for aircraft messages |
| `FLIGHTS_TRIGGER_DATABRICKS` | `true` | `false` skips the flights Databricks hop |
| `MOTHERDUCK_DATABASE` | `flights` | MotherDuck database for the bridge |
| `MOTHERDUCK_TABLE` | `flights_positions` | MotherDuck table for the bridge |
| `SEC_USER_AGENT` | `VoltScope Research voltscope@example.com` | Descriptive User-Agent the SEC requires |

### Workflow inputs

Two workflows accept a manual input, both under `workflow_dispatch`:

| Workflow | Input | Default | Purpose |
|---|---|---|---|
| `crypto_to_kafka.yml` | `coins` | `100` | Top coins to fetch |
| `crypto_to_kafka.yml` | `trending` | `20` | Trending coins to fetch |
| `release.yml` | `tag`, `ref` | - | Release tag and source ref |

### The static live lane needs no configuration

The five-minute lane reuses `DATABRICKS_HOST`, `DATABRICKS_TOKEN`,
`DATABRICKS_WAREHOUSE_ID`, and the Kafka secrets. Its optional overrides are
listed in the exporter table above (`LIVE_OUT`, `LIVE_WINDOW_MINUTES`,
`LIVE_MAX_ROWS`, `LIVE_MAX_WAIT`, `DATABRICKS_JOB_ID`).

With a relay URL the card shows shared presence; without one it shows `1 here`
and says that it counts this tab only. The relay data path serves a 20-second
cache instead of the five-minute workflow cadence.

### Discovering the variables yourself

Nothing above is hand-maintained magic: each table can be regenerated from the
code in a few seconds. Run these from the repository root.

```bash
# 1. Every Python environment read
grep -rn "os.environ\|os.getenv" --include=*.py . | grep -v -e .venv -e node_modules

# 2. Every Node environment read (the cache scripts)
grep -rho "process\.env\.[A-Za-z0-9_]*" scripts/*.mjs | sort -u

# 3. Every secret and variable a workflow consumes, with counts
grep -rho "secrets\.[A-Za-z0-9_]*" .github/workflows/*.yml | sort | uniq -c | sort -rn
grep -rho "vars\.[A-Za-z0-9_]*"    .github/workflows/*.yml | sort | uniq -c | sort -rn

# 4. Every CLI flag, which is also the override for its env var
for f in producer_dual.py producer_crypto.py producer_flights.py scripts/*.py; do
  echo "--- $f"; python "$f" --help 2>/dev/null | head -20
done

# 5. The non-Python surfaces
cat workers/live/wrangler.toml            # Worker vars + bindings
cat docs/data/live-config.json            # browser feature flags and URLs
grep -rn "localStorage" docs/assets/js/*.js   # persisted preferences
grep -rn "params.get" docs/assets/js/*.js     # shareable URL hash keys
```

Two runtime checks are quicker than reading:

```bash
python producer_dual.py --list-zones        # zone registry, defaults included
python producer_dual.py --dry-run --zone NSW1,SA1   # proves the current env works
```

`databricks bundle validate --target dev` reports a missing bundle variable by
name, and the exporter's exit code `2` names every missing `DATABRICKS_*`
setting at once.

### Adding a new variable (contributor checklist)

1. **Pick the prefix for its lane** - `KAFKA_`, `ENERGY_`, `LIVE_`, `CRYPTO_`,
   `FLIGHTS_`, `MOTHERDUCK_`, and `DATABRICKS_` are already in use. A new feed
   should add its own prefix rather than reuse one.
2. **Read it through the existing helper**, with a default that keeps a fork
   working: `env_str("X")` or `env_int("X", 48)`. Treat empty as unset.
3. **Expose a matching CLI flag** whose default is the environment value, e.g.
   `parser.add_argument("--window-days", type=int, default=env_int("ENERGY_WINDOW_DAYS", 30))`.
   That keeps `--help` truthful and makes local runs reproducible.
4. **Wire it into the workflow consciously**: `${{ vars.X || 'default' }}` for a
   non-secret, `${{ secrets.X }}` for anything credential-like. Only the
   publishing workflows should request `contents: write`.
5. **Never print a secret.** Log the shape of a value (`host`, `length`) rather
   than its contents; the preflight script shows the pattern.
6. **Document it here**, in the group table it belongs to, with default, what
   reads it, and what breaks without it.
7. **Prove it**: `ruff check .`, `uv run pytest`, and a `--dry-run` of the
   affected script.
8. **Nothing file-based gets committed.** `aiven_ca.pem`, `.databricks/`,
   `.venv/`, `.wrangler/`, `.dev.vars`, and build output are already in
   `.gitignore`; extend it rather than adding an exception.

---

## Dashboard guide

The dashboard is a single static page. All state lives in the browser and, when shared, in the URL hash.

### Interactions

| Action | Result |
|---|---|
| Hover a column | Tooltip with timestamp, zone, source, price |
| Click a column | Pin the reading in **Focus** |
| Drag across the timeline | Brush a time window |
| Double-click the timeline | Clear the brush |
| Drag the scene | Orbit the camera |
| Scroll | Zoom |
| Right-drag | Pan |
| Replay button / `Space` | Play or pause the session |
| Speed selector | 1x, 2x, 4x |
| `1` / `2` / `3` | Overview / profile / top camera |
| `F` | Focus the selected column |
| `R` | Refresh the snapshot |
| `L` | Toggle auto refresh |
| Live card | People viewing now (relay), peak, and the last live push |
| `Esc` | Clear selection |
| `?` | Open help |
| Share button | Copy a URL that reproduces the current view |

### Filters

| Control | Options | Notes |
|---|---|---|
| Sources | AEMO, Elecz, ENTSO-E | At least one source stays enabled |
| Country | All countries, plus every country in the snapshot | Populated from zone prefixes |
| Zone | All zones in the selected country, plus every zone in the snapshot (`DE_LU`, `FR`, `SE3`, ...) | Populated from the snapshot |
| Window | 6h, 24h, 7d, 30d, All | Anchored on the newest raw row |
| Price baseline | Window, Zero | Window starts at the session low; Zero keeps a truthful origin |
| Series mode | Raw, Indexed | Indexed rebases each zone to 100 at its first visible reading |

### Theme and persistence

- Theme and auto-refresh preference are stored in `localStorage` under `voltscope.theme` and `voltscope.live`.
- Filter state is encoded in the URL hash so a shared link is reproducible.
- The page polls `data/index.json` every 60 seconds, revalidates it with an ETag, and downloads only the day shards inside the selected date range. If shards are missing, it falls back to `data/energy.json`.
- The live lane polls `data/live.json` every 12 seconds and merges only new points; when `live_url` points at the relay it polls `/api/live` instead and falls back to the file on error. Presence is pushed over a WebSocket.
- The boot overlay hides only after the scene and snapshot are ready, with a 15-second failure timeout.

---

## Operations

### Runbook

1. **Check the producer workflow.** If it failed, the publish workflow will not receive a `workflow_run` event. Run **Energy Market Data to Kafka** manually from the Actions tab.
2. **Check the Databricks job run.** The producer workflow calls `/api/2.1/jobs/run-now` with the configured job id. A failed run usually means the secret scope, CA volume, checkpoint volume, or Kafka credentials are wrong.
3. **Check the exporter run.** The publish workflow logs the table, row count, sources, latest reading, and query time in the job summary.
4. **Check freshness.** The exporter warns when the newest row is more than 120 minutes old. The dashboard status chip also shows the snapshot age.
5. **Check the published artifacts.** A missing or invalid `docs/data/index.json` or `docs/data/days/` makes the dashboard fall back to `energy.json`, then to demo data.

### Common failures

| Symptom | Likely cause | Fix |
|---|---|---|
| Producer logs `ENTSOE_API_KEY not set, skipping` | Missing secret or local env var | Add `ENTSOE_API_KEY`; Elecz can still publish |
| Producer logs `Unknown zone` | Zone code not in `ZONE_REGISTRY` | Use a code from `--list-zones` or add one `ZoneConfig` line |
| Producer logs `skipping to keep the EUR/MWh contract` | Elecz returned a non-EUR zone | Expected for non-DE Elecz zones; leave it disabled or add conversion |
| Producer logs `Elecz response format unexpected` | Upstream response changed | Inspect the response and update the field mapping |
| Kafka send error / TLS failure | CA file missing or password wrong | Recreate `aiven_ca.pem`; verify `KAFKA_PASSWORD`; run `python scripts/preflight_kafka.py` to find the broken layer |
| `Failed to create new KafkaAdminClient SQLSTATE: XXKST` | Host dead, CA unreadable, bad password or missing topic - Spark reports all four the same way | Run `python scripts/preflight_kafka.py`. The notebook itself now fails with its own message (`Cannot read secret kafka-scope/kafka-bootstrap`, `Kafka CA bundle not found at ...`) before Spark is involved |
| `Cannot read secret kafka-scope/kafka-bootstrap` | The Aiven service was recreated and the host was never stored | `databricks secrets put-secret kafka-scope kafka-bootstrap` with the new `host:port` |
| Job succeeds but writes 0 rows | Checkpoint offsets come from an older service | `python scripts/reset_kafka_checkpoints.py --force`, with the streams stopped |
| Job fails with `INTERNAL_ERROR`, no traceback | Free Edition fair-use quota: compute is shut down for the rest of the day | Wait for the reset; keep the cadence in `.github/workflows/*` and the timeouts in `resources/*.yml` so the quota is not spent on runs that start tasks they do not need |
| Trigger logs `run-now -> HTTP 404 FEATURE_DISABLED` ("Triggering new runs ... is currently disabled temporarily") | Free Edition fair-use quota exhausted: job runs are disabled for the org until the quota resets | Wait for the quota reset (usually next day; a month in extreme cases). The workflows now exit `75`, log a warning, and skip the tick instead of retrying. Do not loop; reduce cadence if it recurs |
| Exporter returns `400` on `/api/2.0/sql/statements` ("The request could not be processed by the warehouse") or warehouse start returns `RESOURCE_EXHAUSTED` | Free Edition quota, or the workspace was paused after roughly 4 days without a browser sign-in | Open the workspace in a browser, go to **SQL Warehouses**, start it, and run `SELECT 1` in the SQL editor. CLI/API activity does not reset the inactivity clock. The exporters now start a stopped warehouse explicitly and return `75` when it cannot start |
| Trigger/exporter exits `75` | Databricks compute is temporarily unavailable (Free Edition quota or paused workspace); the workflow warns and keeps the previous snapshot live | Not a bug: check the warning, recover as above, and let the next scheduled run retry |
| Databricks job fails immediately | Secret scope or volume missing | Create `kafka-scope` and the Unity Catalog volumes |
| Exporter exits `2` | Missing `DATABRICKS_HOST`, `DATABRICKS_TOKEN`, or `DATABRICKS_WAREHOUSE_ID` | Set the secret/variable; rerun |
| Exporter returns `401` / `403` | Expired or under-scoped token | Rotate the token; confirm warehouse access |
| Exporter returns `404` | Wrong table name or schema | Set `ENERGY_TABLE`; verify the table exists |
| Exporter logs `table returned no usable price rows` | Empty table or all rows invalid | Run the producer and Databricks job; inspect the table |
| Snapshot unchanged | Payload identical after normalization | Expected; the workflow skips the commit |
| Dashboard shows demo data | Snapshot missing, empty, or invalid JSON | Run the exporter; validate the JSON |
| Live card says `1 here` | Relay not reachable or `live-config.json` has `enabled: false` | The Worker is deployed at `https://voltscope-live.md-sarfarazalam840.workers.dev`; each page joins its own room (`energy`, `crypto`, `finance`, `tech`) so the counter is per-page. Without a relay the chip counts this tab only. |
| Live card says `warming` | `live_feed.yml` has not published `live.json` yet | Run **Live Databricks Feed** manually once |
| Live card data is minutes old | GitHub cron drift or a slow Databricks run | Check the live workflow; deploy the relay for a 20-second path |
| Dashboard is stale | Pages build pending or browser cache | Wait for Pages, hard reload, check the workflow |
| Pages 404 | Pages source not `main` / `docs` | Fix **Settings → Pages** |

### Credential rotation

1. Rotate the Aiven Kafka password in the Aiven console.
2. Update the GitHub secret `KAFKA_PASSWORD`.
3. Update the Databricks secret `kafka-scope/aiven-password`.
4. Rotate the Databricks token in the workspace.
5. Update the GitHub secret `DATABRICKS_TOKEN`.
6. Run both workflows manually and confirm fresh rows and a new snapshot.

### Replacing the Kafka service (for example onto the free tier)

1. Create the new service, copy its **Service URI** host:port.
2. `databricks secrets put-secret kafka-scope kafka-bootstrap` and
   `... aiven-password`.
3. Update the GitHub secrets `KAFKA_BOOTSTRAP`, `KAFKA_PASSWORD`, `KAFKA_CA_PEM`.
4. `databricks fs cp aiven_ca.pem dbfs:/Volumes/workspace/default/energy_realtime/aiven_ca.pem`
5. `python scripts/create_kafka_topics.py` (2 partitions, 3-day retention).
6. `python scripts/preflight_kafka.py` (DNS, TCP, TLS, SASL, topics, budget).
7. `python scripts/reset_kafka_checkpoints.py --force`, with nothing running.
8. `databricks bundle deploy --target prod` and run the jobs once.

Full runbook: [`docs/kafka-free-tier.md`](docs/kafka-free-tier.md).

### Cost and limits

- **GitHub Actions**: free minutes depend on the repository plan; the producer runs for a few minutes every 2 hours.
- **Live lane**: the 30-minute workflow adds one producer run, one Databricks job, and one small commit per changed interval. On a public repository the runner minutes are free, but Databricks compute is not. The schedules were reduced from 5–30 minutes because Databricks Free Edition shuts compute down once its daily fair-use quota is spent.
- **Databricks Free Edition availability**: no SLA. The fair-use quota can disable compute for the rest of the day (or a month in extreme cases), and a workspace left without a browser sign-in for about four days can refuse to start its SQL warehouse for scheduled callers. The code classifies these responses, exits `75` (warn + skip), and keeps the last published snapshot live; it cannot avoid the quota or the inactivity pause itself.
- **GitHub Pages**: static hosting is free for public repositories, subject to GitHub's published limits.
- **Aiven Kafka** and **Databricks** are external services and bill according to their own plans. The Databricks Free Edition has compute and volume limits.
- The exporter caps history at **30 days** and **80,000 rows** by default.
- The publish workflow has an **18-minute** timeout.
- The dashboard polls every **60 seconds**; it does not query Databricks directly.

---

## Security model

VoltScope is designed so the public artifact contains no credentials.

- **No token in the browser.** The dashboard fetches a static JSON file. The Databricks token exists only in GitHub Actions secrets.
- **No credential in source.** The Kafka password is resolved by `read_kafka` via `secret()` at query time on the SQL warehouse.
- **Public AEMO feed.** NEMWeb prices require no API key; the optional ENTSO-E key lives only in GitHub Actions secrets and the browser never sees it.
- **No secrets in git.** The repository ignores `.databricks/`, local bundle state, and Python build output. `aiven_ca.pem`, tokens, and passwords must never be committed.
- **Identifier validation.** The exporter rejects table names that do not match `[A-Za-z0-9_.\-]+` before quoting them.
- **Narrow write scope.** Only the publish workflow requests `contents: write`; the producer workflow does not.
- **Public by design.** The snapshot contains market prices, zones, sources, and timestamps. It contains no personal data.
- **Least privilege is still manual.** Use a dedicated Databricks token with access only to the required warehouse and table. Rotate it on a schedule.
- **Kafka endpoint and username are not secrets.** The notebook contains the bootstrap host and `avnadmin`; the password is the secret. Treat the CA certificate as public material.

Recommended hardening:

- Protect `main` with required reviews and status checks.
- Restrict who can edit Actions secrets and variables.
- Use environment-scoped secrets for production.
- Add a secret scanner such as GitHub secret scanning or `gitleaks` to CI.
- Pin third-party Actions by commit SHA instead of a moving tag.
- Add a content security policy to the Pages site if you vendor Three.js.

---

## Testing and quality

### What runs today

```bash
uv sync --dev
uv run pytest
ruff check .
```

`tests/conftest.py` configures Databricks Connect and falls back to serverless compute when no cluster is specified. The included `tests/sample_taxis_test.py` is a template smoke test against `samples.nyctaxi.trips`; it verifies the test harness, not the energy pipeline.

The dashboard has its own workflow (`dashboard-quality.yml`, pull requests and manual dispatch). It validates the published `energy.json` contract, rebuilds the schema v2 shards, checks that every day file matches the manifest, then runs the local load and Playwright audit. It never calls the live Pages host or Databricks.

### Manual smoke tests

```bash
# List the zone registry
python producer_dual.py --list-zones

# Fetch the public AEMO prices without producing to Kafka
python producer_dual.py --dry-run --zone NSW1,SA1

# Validate the exporter without writing
python scripts/export_dashboard_data.py --dry-run

# Validate the live tail exporter without writing
python scripts/export_live_data.py --dry-run

# Validate the snapshot shape
python -c "import json; d=json.load(open('docs/data/energy.json')); assert d['schema_version']==1; assert d['points']; print(len(d['points']), 'points')"

# Serve the dashboard
python -m http.server 8000 --directory docs
```

Check the dashboard at desktop and mobile widths, toggle dark/light, test keyboard shortcuts, and enable **Reduce motion** in the OS to confirm the replay and reveal animations respect it.

### Load and user tests

The dashboard has a repeatable load and browser audit suite in `tests/load/`. It
serves a local mirror of `docs/`, so it never touches the public Pages host.

```bash
node tests/load/serve_docs.mjs --root docs --port 8000 --workers 4
node tests/load/load_test.mjs --users 1000 --duration 60 --scenario revalidate
python tests/load/generate_snapshot.py --points 80000 --zones 49 --out tests/load/data/energy-80k.json
python tests/load/ui_audit.py --snapshot tests/load/data/energy-80k.json --label 80k --soak 5
```

At 1000 concurrent users against the 80k-row snapshot, ETag revalidation holds
p95 at 298 ms with 0.6 KB per poll (about 24.5 GB/month if those users stayed
connected 24/7). The old cache-busting behaviour needs 878 KB per poll and about
37.9 TB/month. The browser audit passes 64/64 checks on the published sample, a
10k-row snapshot, and an 80k-row snapshot at desktop and mobile widths.

Never run a load test against the live site; GitHub's Acceptable Use policy
forbids unsolicited load. See [`tests/load/README.md`](tests/load/README.md) for
scenarios, budgets, and results.

### Diagram validation

The interactive diagrams are generated from JSON specifications with [Archify](https://github.com/tt-a1i/archify). `finalize` runs validation, delivery, strict provenance, and the browser gate in one pass:

```bash
ARCHIFY=/path/to/archify/archify/bin/archify.mjs
node "$ARCHIFY" finalize architecture docs/diagrams/specs/architecture.json docs/diagrams/architecture.html --quality showcase --json
node "$ARCHIFY" finalize dataflow docs/diagrams/specs/dataflow.json docs/diagrams/dataflow.html --quality showcase --json
```

A passing receipt writes the self-contained HTML artifact plus a delivery receipt beside it. If a gate fails, edit the spec and rerun the same command; do not hand-edit the generated HTML.

The editorial pipeline follows the [diagram-design](https://github.com/cathrynlavery/diagram-design) rules: 4px grid, 1px hairlines, 6px radius, one accent family, one primary path, mono only for technical sublabels, and no shadows. It is hand-authored inline SVG, so it needs no generator at runtime and stays readable offline.

After a diagram change, refresh the preview images used by this README and the gallery:

```powershell
chrome --headless=new --disable-gpu --no-sandbox --hide-scrollbars `
  --user-data-dir="$env:TEMP\chrome-diagram" `
  --window-size=1440,900 `
  --screenshot="docs/assets/diagrams/architecture-preview.png" `
  "http://localhost:8000/diagrams/architecture.html"
```

Repeat for `dataflow.html` and, with `--window-size=1440,1000`, `pipeline.html`.

---

## Deployment

### GitHub Pages

1. Open **Settings → Pages**.
2. Set **Source** to **Deploy from a branch**.
3. Choose branch `main` and folder `/docs`.
4. Save. The site builds on the next push to `main`.
5. Optional: set the custom domain to `mdsaifedu.eu.cc` and enable HTTPS.

`docs/.nojekyll` disables Jekyll processing, so files and folders that start with an underscore are served as-is.

The publish workflow commits `docs/data/energy.json`, `docs/data/index.json`, the day shards, and `docs/data/live.json` with `[skip ci]`, which prevents an artifact commit from retriggering the workflow. It compares the normalized payload and skips the commit when only timestamps or query timings changed.

### Live relay (Cloudflare Worker)

The shared presence counter runs as a Cloudflare Worker (`workers/live`). Every page joins its own presence room — `energy`, `crypto`, `finance`, `tech` — through `/ws?room=...` and `/api/presence?room=...`, and the worker gives each room its own Durable Object so the live counters are independent.

```bash
cd workers/live
wrangler login                       # one-time, OAuth
wrangler kv namespace create LIVE_CACHE   # one-time; copy the id into wrangler.toml
wrangler secret put DATABRICKS_HOST       # optional, for /api/live
wrangler secret put DATABRICKS_TOKEN      # optional, dedicated read-only token
wrangler secret put DATABRICKS_WAREHOUSE_ID
wrangler deploy
```

The current deployment is `https://voltscope-live.md-sarfarazalam840.workers.dev`. Per-page presence is active: each page joins its own room (`energy`, `crypto`, `finance`, `tech`) through `/ws?room=...` and `/api/presence?room=...`, backed by a separate Durable Object per room. `/api/live` returns `502` until the three `DATABRICKS_*` Worker secrets are set; until then the page reads points from `data/live.json` (the `live_url` fallback), which is the documented configuration in `docs/data/live-config.json`.

### Databricks bundle

```bash
databricks bundle validate --target dev
databricks bundle deploy --target dev
databricks bundle run energy_kafka_job --target dev

databricks bundle deploy --target prod
databricks bundle run energy_kafka_job --target prod
```

The production target deploys one copy under `/Workspace/Users/ajaysin840@gmail.com/.bundle/energy_realtime/prod` and grants `CAN_MANAGE` to the configured owner. Adjust the workspace host, root path, catalog, and permissions in `databricks.yml` for your own account before deploying.

### First-run checklist

- [ ] Kafka topics `energy-prices`, `crypto-market`, `flights-positions` exist with 2 partitions and 3-day retention (`scripts/create_kafka_topics.py`).
- [ ] `python scripts/preflight_kafka.py` passes every layer.
- [ ] `aiven_ca.pem` exists in the Unity Catalog volume.
- [ ] Checkpoint volume exists.
- [ ] Databricks secrets `kafka-scope/kafka-bootstrap` and `kafka-scope/aiven-password` exist.
- [ ] Checkpoints were reset after the service change (`scripts/reset_kafka_checkpoints.py --force`).
- [ ] SQL warehouse id is stored in `DATABRICKS_WAREHOUSE_ID`.
- [ ] `DATABRICKS_HOST` and `DATABRICKS_TOKEN` are stored as secrets.
- [ ] The Databricks job runs successfully once.
- [ ] The exporter writes a non-empty `docs/data/energy.json`, `docs/data/index.json`, and at least one day shard.
- [ ] Pages is configured for `main` / `docs`.
- [ ] The dashboard shows live rows, not demo data.
- [ ] Optional: `docs/data/live.json` exists and `live-config.json` points at the relay.

---

## Known limitations

**Fixed since last publish**

- **Finance live status overlapping the search ticker.** The `.status` chip in the shared shell (`docs/assets/css/crypto.css`) had `white-space: nowrap` with no width bound, so a long status-sub line such as `27 filers · filed 2026-10-30 (2 days ago)` spilled over the topbar search box. The chip now caps at 46% of the topbar and ellipses `status-text` / `status-sub`, so the per-page presence relay and search stay readable on crypto, finance, and tech pages.

- **`startingOffsets=latest` can skip data.** If the Databricks job is down while the producer writes, those offsets are not replayed. Use `earliest` or a stored offset policy if exact-once ingest matters.
- **Delta writes are append-only.** There is no `MERGE` deduplication in the table; duplicates are removed only when the snapshot is built.
- **The public history is capped.** The exporter defaults to 30 days and 80,000 rows. Older rows remain in Delta but are not published.
- **Realtime is layered, not absolute.** The static path polls a committed `live.json`; freshness depends on a 30-minute GitHub cron that can drift. The relay can add a 20-second `/api/live` cache, but the current deployment serves presence only and reads points from `data/live.json`.
- **Presence needs the relay.** GitHub Pages cannot count visitors. The relay is deployed at `https://voltscope-live.md-sarfarazalam840.workers.dev`, so each page now keeps its own room-based counter (`energy`, `crypto`, `finance`, `tech`); do not read one page's number as a site-wide audience metric. Without the relay the chip counts this tab only and says so.
- **Only the newest day changes.** Completed UTC-day shards are immutable, so a late-arriving row for a past day needs a full shard rebuild, not an in-place merge.
- **Free Edition pauses compute.** The fair-use quota shuts compute down for the rest of the day (a month in extreme cases), and a workspace that goes ~4 days without a browser sign-in can refuse to start its SQL warehouse for scheduled callers. The workflows now use quota-friendly cadences, disable job queues, start a stopped warehouse explicitly, and exit `75` (warn + skip) instead of failing in a retry loop. Keeping it available still needs a browser sign-in to the workspace every 2–3 days, or a paid tier.
- **The template tests are not pipeline tests.** `sample_taxis_test.py` exercises Databricks Connect, not the energy contract.
- **Three.js is vendored, not upgraded automatically.** `docs/assets/vendor/three/` pins r169. Refresh those files together with any addon import when you upgrade.
- **The demo fallback is synthetic.** It is deterministic and clearly labelled, but it is not market data.
- **Elecz is DE-only by default.** Other Elecz zones return local currency (`SEK`, `DKK`, `NOK`), so the producer skips them instead of publishing a mixed-unit price.
- **AEMO prices are FX-converted.** AEMO publishes AUD/MWh. VoltScope converts with the daily Frankfurter AUD/EUR reference rate, so FX movements affect the EUR/MWh comparison lane; the original AUD price and conversion rate remain in Kafka.
- **NEMWeb is a file feed, not a REST API.** The producer downloads the newest zipped C/I/D/F CSV report and maps the table's declared columns; AEMO may change report schemas or availability.
- **Older Elecz rows predate the unit conversion.** Rows written before the c/kWh to EUR/MWh fix stay on the old scale in Delta for up to 30 days.
- **The all-zones view is dense.** Each zone gets its own lane; lane labels are collision-culled as the camera moves. Pick a country or zone for a clean view.
- **ENTSO-E publishes day-ahead prices in the afternoon.** The producer reads a 48-hour lookback so a run still finds the latest published series.
- **Zone coverage is configurable.** The registry includes five AEMO NEM regions and 48 ENTSO-E bidding zones; `AEMO_REGIONS`, `ENTSOE_ZONES`, and `ELECZ_ZONES` limit a run.
- **There is no alerting.** A failed workflow or stale snapshot is visible in Actions and the dashboard, but it does not page anyone.
- **Upstream APIs can change.** Elecz is an undocumented spot endpoint; a response change requires a producer update.
- **The bundle targets are account-specific.** `databricks.yml` contains a workspace host, owner, and root path. Change them before deploying elsewhere.

---

## Roadmap

- [ ] Add contract tests for the Kafka message and snapshot schema.
- [ ] Add data-quality expectations in the Databricks pipeline.
- [ ] Replace append-only ingest with `MERGE` and a watermark for idempotent rows.
- [ ] Add freshness alerting to GitHub Issues or a webhook.
- [x] Add multi-zone support: 48 ENTSO-E zones across 34 countries.
- [x] Add public AEMO five-minute NEM dispatch prices with regional lanes.
- [x] Add per-zone lanes, country colours, and a country filter to the scene and timeline.
- [x] Add schema v2 UTC-day shards and a date picker.
- [x] Deploy the presence relay and keep the static live tail as the data path.
- [ ] Move the relay onto the live data path once its Databricks secrets are set.
- [ ] Add non-DE Elecz zones with EUR conversion.
- [ ] Add forecast vs actual overlays and negative-price callouts.
- [x] Vendor Three.js for offline and air-gapped use.
- [ ] Add Terraform or Pulumi for Kafka, volumes, and warehouse resources.
- [ ] Pin third-party Actions by commit SHA.
- [ ] Add a screenshot regression check for the dashboard and diagrams.

---

## Contributing

1. Fork the repository and create a branch from `main`.
2. Install dependencies with `uv sync --dev`.
3. Keep the data contract stable. If you change `points`, `meta`, `schema_version`, `index.json`, or the day-shard row shape, update the exporter, the shard writer, the dashboard parser, and [docs/README.md](docs/README.md) together.
4. Keep the configuration reference truthful. If you add, rename, or remove a setting, update the matching table in [Configuration](#configuration), add the workflow wiring, and follow the [contributor checklist](#adding-a-new-variable-contributor-checklist) so the discovery commands still find it. See [Discovering the variables yourself](#discovering-the-variables-yourself) when you need the current list.
5. Run `ruff check .` and `uv run pytest`.
6. Serve `docs/` locally and test the dashboard at desktop and mobile widths.
7. If you change a diagram, edit the JSON spec and validate it with Archify before committing the generated HTML.
8. Do not commit secrets, `aiven_ca.pem`, `.databricks/`, or generated build output.
9. Open a pull request with a short description, test evidence, and screenshots for UI changes.

Commit messages in this repository follow Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:`, `ci:`).

---

## License

MIT. See [LICENSE](LICENSE).

---

## Acknowledgements

- [Databricks](https://www.databricks.com/) for the Declarative Automation Bundle template, Delta Lake, and the SQL Statement API.
- [Aiven](https://aiven.io/) for managed Kafka.
- [ENTSO-E](https://transparency.entsoe.eu/) and [Elecz](https://elecz.com/) for the public price feeds.
- [AEMO NEMWeb](https://www.nemweb.com.au/REPORTS/CURRENT/DispatchIS_Reports/) for free public five-minute NEM dispatch reports.
- [Three.js](https://threejs.org/) for the WebGL stage.
- [Archify](https://github.com/tt-a1i/archify) for the interactive architecture and data-flow diagrams.
- [diagram-design](https://github.com/cathrynlavery/diagram-design) for the editorial diagram rules used by the pipeline overview.
- GitHub Pages and GitHub Actions for free hosting and automation.

---

## Links

- **Live dashboard:** <https://mdsaifedu.eu.cc/Energy-realtime/>
- **Diagram gallery:** <https://mdsaifedu.eu.cc/Energy-realtime/diagrams/>
- **Dashboard docs:** [docs/README.md](docs/README.md)
- **Databricks bundles:** <https://docs.databricks.com/dev-tools/bundles/>
- **Databricks SQL Statement API:** <https://docs.databricks.com/api/workspace/statementexecution>
- **Kafka on Aiven:** <https://docs.aiven.io/docs/products/kafka>
- **Three.js:** <https://threejs.org/docs/>
