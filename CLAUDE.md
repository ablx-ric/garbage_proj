# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Garbage-collection route optimization for Chachapoyas (Amazonas, Peru) over a directed OSM road graph. Code, comments, output and docs are in Spanish; match that.

## Commands

Environment is managed with `uv` (Python 3.10). Run everything **from the repo root**: several scripts use cwd-relative paths like `data/...` and `outputs/...`.

```bash
uv sync                                   # install deps
uv run python src/main.py                 # run the 3 algorithms on all 5 sectors and print the comparison table
uv run python src/dcpp.py                 # run one algorithm on its own (also voraz.py, carp_tabu.py, dijkstra.py)
uv run python src/zonificacion_kmeans.py  # re-sectorize using the saved centroids (add --recluster for a new K-Means run)
uv run python -m src.visor_rutas          # regenerate outputs/visor_rutas.html (must be run with -m from the root)
uv run python src/exportar_powerbi.py     # export results to outputs/powerbi/rutas_chachapoyas.xlsx for Power BI
uv run streamlit run src/dashboard.py     # Streamlit dashboard at http://localhost:8501 (reads that same Excel)
uv run python src/editor_grafo_chachapoyas.py  # web graph editor at http://localhost:8000
uv run python src/visor_live_sectores.py       # live sector viewer, also on port 8000 (run only one at a time)
```

The repo has no test suite, linter config, or CI. To check a change, run `src/main.py` and compare against the results table in `README.md` (DCPP total 169.82 km, Voraz 217.27 km, CARP+Tabú 209.75 km). Distances must be identical on every run; CPU times vary by machine. If a change is supposed to shift those numbers, update `README.md`, `docs/algoritmos.md` and `docs/articulo_cientifico.md` too.

Keep the algorithms deterministic: string node IDs make `set` iteration order change between processes (hash randomization), so never let a choice or tie-break depend on iterating a `set`. Iterate `sorted(...)` or use a `dict`/list to preserve order. CARP also seeds `random` with 42.

## Pipeline and data flow

`grafo_chachapoyas.py` (OSM download) → `editor_grafo_chachapoyas.py` (manual fixes) → `dedup_edges.py` → `zonificacion_kmeans.py` → `main.py` / `visor_rutas.py`.

- `data/grafo_chachapoyas_corregido.graphml` is the hand-corrected **source of truth** for routing. The editor writes it, with backups in `backups/`. The original OSM graph is much larger (~846 nodes) and is never used for routing.
- `data/sectores.json` holds the **static** sector assignment (`sectores`: node→sector, `centroids`, `excluded`, `excluded_edges`). The routing algorithms read sectors from here, not from `grafo_chachapoyas_sectorizado.graphml`. The sectorized graph is only used by the viewers. Nodes missing from `sectores` fall back to the nearest centroid.
- Sector `-1` and `excluded_edges` mark depot access roads (~7.2 km) that don't need collection service. `EXCLUDED_NODES`/`EXCLUDED_EDGES` are hardcoded in `zonificacion_kmeans.py`, and the depot node ID is hardcoded in `src/_data.py`.
- Node IDs are strings: either original OSM numeric IDs or UUIDs for nodes added in the editor. Edges carry a stable `edge_id` attribute, which is the key used for exclusions and editor operations.

## Routing algorithms

- `src/_data.py::_load_data()` is the shared loader. It returns `(G, Gu, depot, sector_edges)`: `G` is the directed `MultiDiGraph` with float `length` and bool `oneway`, `Gu` is its undirected copy, and `sector_edges` maps sector → list of required `(u, v, k)` edges. It reloads from disk on every call; each algorithm calls it per sector.
- `voraz(s)`, `dcpp(s)` and `carp_tabu(s, ...)` all return the same dict contract (`route_nodes`, `total_distance_m`, `total_serviced_m`, `redundancy`, `estimated_time_h` at 5 km/h, `computation_time_s`, plus extras). `main.py` relies on that shape.
- Required edges respect direction (`G`), but deadhead/connection paths are computed on the undirected `Gu`.
- DCPP (`dcpp.py`) balances in/out degree by matching **sink→source** phantom edges with a from-scratch Hungarian algorithm, then builds an Euler circuit with Hierholzer. Phantom edges are expanded into real paths on a copy of `Gu` where already-required streets cost ×100. The direction of the phantom edges was the subject of a past bugfix, so don't reverse it.
- `hungarian`, `_hierholzer` and `dijkstra.py` are deliberately implemented from scratch; `visor_rutas.py` reuses them. Don't swap them for library calls.

## Import quirk

There are two coexisting import styles. `main.py` and the algorithm modules use flat imports (`from _data import ...`); `main.py` adds `src/` to `sys.path`. `visor_rutas.py` adds the repo root and uses `from src.dcpp import ...`. Keep each file's existing style, otherwise the documented run commands break.

## Docs

`docs/algoritmos.md` covers algorithm details and per-sector metrics. `docs/articulo_cientifico.md` is a paper draft. `doc.md` is the original requirements spec for the graph editor.
