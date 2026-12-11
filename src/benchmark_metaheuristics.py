#!/usr/bin/env python
"""
Experimento comparativo completo (30 corridas independientes × 5 metaheurísticas × 5 sectores)
para el Problema de Ruteo de Arcos Capacitado Dirigido (Directed CARP) en Chachapoyas, Perú.

Implementa el protocolo definido en `docs/Metricas-Modelos_Metodos.txt`:
  - 5 enfoques metaheurísticos: GA, ACO, HFPSO, VNS-SA, POA
  - Baseline constructivo (Voraz-Split) y cota inferior exacta (DCPP-Dirigido)
  - 30 corridas independientes por algoritmo y sector (semillas 1..30)
  - Pruebas estadísticas no paramétricas: Friedman, Kruskal-Wallis y Wilcoxon pareado (Holm)
  - Matriz completa de métricas: operativas, económicas, computacionales, equidad y CO2
  - 4 figuras de publicación (300 DPI) + exportación JSON y CSV

Uso: uv run python src/benchmark_metaheuristics.py
"""
import csv
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import networkx as nx
import numpy as np
from PIL import Image
from pyproj import Transformer
from scipy import stats
from shapely.wkt import loads as wkt_loads

from _data import load_sector_meta
from metaheuristics_carp import (
    CAPACITY_SERV_M,
    CO2_KG_PER_L,
    FUEL_L_PER_KM,
    FUEL_PEN_PER_L,
    METAHEURISTICS,
    SHIFT_HOURS,
    SPEED_KMH,
    load_all_instances,
    solve_dcpp_directed,
    solve_greedy_split,
)

N_RUNS = 30
ALGO_ORDER = ["GA", "ACO", "HFPSO", "VNS-SA", "POA"]
ALGO_COLORS = {
    "GA": "#1f77b4",
    "ACO": "#2ca02c",
    "HFPSO": "#ff7f0e",
    "VNS-SA": "#9467bd",
    "POA": "#d62728",
    "Voraz-Split": "#7f7f7f",
    "DCPP-Dirigido (LB)": "#222222",
}

# Variables globales por worker para evitar re-serializar el grafo en cada corrida
_WORKER_INSTANCES = None


def _init_worker():
    global _WORKER_INSTANCES
    _, _, _, _WORKER_INSTANCES = load_all_instances(capacity_m=CAPACITY_SERV_M)


def _run_single(task):
    algo_name, sector_id, seed = task
    inst = _WORKER_INSTANCES[sector_id]
    fn = METAHEURISTICS[algo_name]
    res = fn(inst, seed=seed)
    # Compactar resultado (mantener perm y métricas; omitir route_nodes hasta reconstruir el mejor)
    return {
        "algorithm": algo_name,
        "sector": sector_id,
        "seed": seed,
        "perm": res["perm"],
        "total_distance_km": res["total_distance_km"],
        "total_serviced_km": res["total_serviced_km"],
        "deadhead_km": res["deadhead_km"],
        "redundancy": res["redundancy"],
        "estimated_time_h": res["estimated_time_h"],
        "num_trips": res["num_trips"],
        "fuel_l": res["fuel_l"],
        "fuel_pen": res["fuel_pen"],
        "co2_kg": res["co2_kg"],
        "computation_time_s": res["computation_time_s"],
        "convergence": res["convergence"],
    }


def _verify_route(inst, perm, reported_km):
    route_nodes, total_m, num_trips = inst.build_full_route(perm)
    req_set = {(u, v) for u, v, _ in inst.required}
    traversed = set(zip(route_nodes[:-1], route_nodes[1:]))
    missing = req_set - traversed
    invalid_hops = sum(1 for a, b in zip(route_nodes[:-1], route_nodes[1:]) if not inst.G_nav.has_edge(a, b))
    _, trips = inst.split_trips(perm)
    max_load_m = max(sum(inst.arc_len[a] for a in tr) for tr in trips) if trips else 0.0
    assert len(missing) == 0, f"Sector {inst.sector_id}: {len(missing)} aristas faltantes"
    assert invalid_hops == 0, f"Sector {inst.sector_id}: {invalid_hops} saltos inválidos en G_nav"
    assert max_load_m <= inst.capacity_m + 1e-6, f"Sector {inst.sector_id}: carga {max_load_m} > {inst.capacity_m}"
    assert abs(total_m / 1000.0 - reported_km) < 1e-6, f"Discrepancia distancia: {total_m/1000.0} vs {reported_km}"
    return route_nodes, num_trips


def _holm_bonferroni(pvals: dict) -> dict:
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    m = len(items)
    adjusted = {}
    running_max = 0.0
    for idx, (k, p) in enumerate(items):
        adj = min(1.0, p * (m - idx))
        running_max = max(running_max, adj)
        adjusted[k] = running_max
    return adjusted


def _generate_figures(G, G_nav, depot, instances, meta, summary, raw_runs, best_routes, baseline, dcpp_lb):
    os.makedirs("outputs", exist_ok=True)
    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 10,
        "axes.titlesize": 11,
        "axes.labelsize": 10,
    })

    # ── Figure 1: Georeferenced 5 official URS-MPCH sectors (English labels for paper) ──
    img = np.array(Image.open("docs/mapa-secotes de recoleccion.png").convert("RGB"))
    transformer = Transformer.from_crs("EPSG:4326", "EPSG:32718", always_xy=True)

    def ll2px(lons, lats):
        e, n = transformer.transform(lons, lats)
        px = 422.5 + (e - 181000.0) * (905.0 - 422.5) / 3000.0
        py = 171.0 + (9312000.0 - n) * (656.5 - 171.0) / 3000.0
        return px, py

    fig, axes = plt.subplots(1, 2, figsize=(14.5, 6.8), dpi=300)
    fig.patch.set_facecolor("white")

    ax0 = axes[0]
    ax0.imshow(img)
    for u, v, k, d in G.edges(keys=True, data=True):
        s = d.get("sector", -1)
        geom = d.get("geometry")
        pts = list(wkt_loads(geom).coords) if geom else [(G.nodes[u]["x"], G.nodes[u]["y"]), (G.nodes[v]["x"], G.nodes[v]["y"])]
        pxs, pys = ll2px(np.array([p[0] for p in pts]), np.array([p[1] for p in pts]))
        col = meta[s]["color"] if 0 <= s <= 4 else "#666666"
        ax0.plot(pxs, pys, color=col, lw=1.6 if s >= 0 else 1.1, alpha=0.85, ls="-" if s >= 0 else "--")
    ax0.set_xlim(91, 1116)
    ax0.set_ylim(755, 43)
    ax0.set_title("(a) UTM 18S Registration on URS-MPCH Base Map", fontweight="bold")
    ax0.axis("off")

    ax1 = axes[1]
    ax1.set_facecolor("#fafafa")
    for u, v, k, d in G.edges(keys=True, data=True):
        s = d.get("sector", -1)
        geom = d.get("geometry")
        pts = list(wkt_loads(geom).coords) if geom else [(G.nodes[u]["x"], G.nodes[u]["y"]), (G.nodes[v]["x"], G.nodes[v]["y"])]
        xs, ys = zip(*pts)
        if 0 <= s <= 4:
            ax1.plot(xs, ys, color=meta[s]["color"], lw=1.9, alpha=0.9, zorder=3)
        else:
            ax1.plot(xs, ys, color="#888888", lw=1.3, ls="--", alpha=0.7, zorder=2)

    dx, dy = G.nodes[depot]["x"], G.nodes[depot]["y"]
    ax1.scatter(dx, dy, c="white", edgecolors="black", linewidths=1.8, s=110, marker="s", zorder=6)
    ax1.annotate("Depot", xy=(dx, dy), xytext=(-42, 10), textcoords="offset points",
                 fontsize=9, fontweight="bold",
                 bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="black", lw=0.8), zorder=7)
    handles = [
        Line2D([0], [0], color=meta[s]["color"], lw=2.4,
               label=f"Route {s+1:02d} ({meta[s]['placa']}) — {instances[s].total_serviced_m/1000:.1f} km")
        for s in range(5)
    ]
    handles.append(Line2D([0], [0], color="#888888", lw=1.5, ls="--", label="Depot access (excluded)"))
    handles.append(Line2D([0], [0], marker="s", color="w", markerfacecolor="w", markeredgecolor="k", markersize=7, label="Municipal depot"))
    ax1.legend(handles=handles, loc="lower right", fontsize=8.2, frameon=True, facecolor="white", framealpha=0.95)
    ax1.set_xlabel("Longitude (°)")
    ax1.set_ylabel("Latitude (°)")
    ax1.set_title("(b) Directed Road Network by Official Sector (111.27 km)", fontweight="bold")
    ax1.grid(True, alpha=0.25, ls="--")
    ax1.set_aspect("equal")
    plt.tight_layout()
    fig.savefig("outputs/fig1_official_sectors.png", dpi=300, bbox_inches="tight")
    plt.close(fig)

    # ── Figure 2: City-wide 30-run boxplots + per-sector comparison ──
    fig, axes = plt.subplots(1, 2, figsize=(14.0, 5.4), dpi=300)
    fig.patch.set_facecolor("white")

    # (a) City-wide total distance across 30 runs (paired by seed)
    ax0 = axes[0]
    city_dists = []
    for a in ALGO_ORDER:
        vals = [sum(raw_runs[(a, s, seed)]["total_distance_km"] for s in range(5)) for seed in range(1, N_RUNS + 1)]
        city_dists.append(vals)
    bp = ax0.boxplot(city_dists, tick_labels=ALGO_ORDER, patch_artist=True, widths=0.52,
                     medianprops=dict(color="black", lw=1.6),
                     whiskerprops=dict(lw=1.1), capprops=dict(lw=1.1),
                     flierprops=dict(marker="o", markersize=4, alpha=0.6))
    for patch, a in zip(bp["boxes"], ALGO_ORDER):
        patch.set_facecolor(ALGO_COLORS[a])
        patch.set_alpha(0.75)

    base_tot = sum(baseline[s]["total_distance_km"] for s in range(5))
    lb_tot = sum(dcpp_lb[s]["total_distance_km"] for s in range(5))
    ax0.axhline(base_tot, color="#555555", ls="--", lw=1.4, label=f"Greedy-Split baseline ({base_tot:.1f} km)")
    ax0.axhline(lb_tot, color="#111111", ls=":", lw=1.4, label=f"Uncapacitated DCPP-MST ref. ({lb_tot:.1f} km)")
    ax0.set_ylabel("City-Wide Total Distance (km)")
    ax0.set_title("(a) Distribution Across 30 Independent Runs (All 5 Sectors)", fontweight="bold")
    ax0.grid(True, axis="y", alpha=0.3, ls="--")
    ax0.legend(loc="best", fontsize=8.5, frameon=True)

    # (b) Per-sector mean distance grouped bar chart
    ax1 = axes[1]
    x = np.arange(5)
    width = 0.14
    offsets = np.linspace(-2.5 * width, 2.5 * width, 6)
    plot_algos = ["Voraz-Split"] + ALGO_ORDER
    for idx, a in enumerate(plot_algos):
        if a == "Voraz-Split":
            ys = [baseline[s]["total_distance_km"] for s in range(5)]
            lbl = "Greedy-Split"
        else:
            ys = [summary["per_sector"][str(s)][a]["mean_km"] for s in range(5)]
            lbl = a
        ax1.bar(x + offsets[idx], ys, width=width * 0.92, label=lbl, color=ALGO_COLORS[a], alpha=0.88)
    ax1.set_xticks(x)
    ax1.set_xticklabels([f"Route {s+1:02d}\n({meta[s]['placa']})" for s in range(5)], fontsize=8.8)
    ax1.set_ylabel("Mean Total Distance (km)")
    ax1.set_title("(b) Mean Route Distance per Official URS-MPCH Sector", fontweight="bold")
    ax1.grid(True, axis="y", alpha=0.3, ls="--")
    ax1.legend(loc="upper left", ncol=2, fontsize=8.0, frameon=True)

    plt.tight_layout()
    fig.savefig("outputs/fig2_benchmark_comparison.png", dpi=300, bbox_inches="tight")
    plt.close(fig)

    # ── Figure 3: Convergence curves (mean ± 1 SD over 30 runs) across all 5 sectors ──
    fig, axes = plt.subplots(2, 3, figsize=(14.5, 8.2), dpi=300)
    fig.patch.set_facecolor("white")
    axes_flat = axes.ravel()

    for s in range(5):
        ax = axes_flat[s]
        for a in ALGO_ORDER:
            curves = np.array([raw_runs[(a, s, seed)]["convergence"] for seed in range(1, N_RUNS + 1)])
            iters = np.arange(curves.shape[1])
            mean_c = curves.mean(axis=0)
            std_c = curves.std(axis=0)
            ax.plot(iters, mean_c, color=ALGO_COLORS[a], lw=1.8, label=a)
            ax.fill_between(iters, mean_c - std_c, mean_c + std_c, color=ALGO_COLORS[a], alpha=0.14)
        ax.axhline(baseline[s]["total_distance_km"], color="#555555", ls="--", lw=1.1, label="Greedy-Split")
        ax.set_title(f"Route {s+1:02d} ({meta[s]['placa']}) — {instances[s].total_serviced_m/1000:.1f} km served", fontsize=9.8, fontweight="bold")
        ax.set_xlabel("Iteration")
        ax.set_ylabel("Total Distance (km)")
        ax.grid(True, alpha=0.25, ls="--")

    # Panel 6: City-wide aggregated convergence
    ax_tot = axes_flat[5]
    for a in ALGO_ORDER:
        curves_tot = sum(
            np.array([raw_runs[(a, s, seed)]["convergence"] for seed in range(1, N_RUNS + 1)])
            for s in range(5)
        )
        iters = np.arange(curves_tot.shape[1])
        mean_c = curves_tot.mean(axis=0)
        std_c = curves_tot.std(axis=0)
        ax_tot.plot(iters, mean_c, color=ALGO_COLORS[a], lw=2.0, label=a)
        ax_tot.fill_between(iters, mean_c - std_c, mean_c + std_c, color=ALGO_COLORS[a], alpha=0.15)
    ax_tot.axhline(base_tot, color="#555555", ls="--", lw=1.2, label="Greedy-Split")
    ax_tot.set_title("City-Wide Total (Sum of 5 Sectors)", fontsize=9.8, fontweight="bold")
    ax_tot.set_xlabel("Iteration")
    ax_tot.set_ylabel("Total Distance (km)")
    ax_tot.grid(True, alpha=0.25, ls="--")
    ax_tot.legend(loc="upper right", fontsize=8.0, ncol=2, frameon=True)

    plt.tight_layout()
    fig.savefig("outputs/fig3_convergence_curves.png", dpi=300, bbox_inches="tight")
    plt.close(fig)

    # ── Figure 4: Best metaheuristic routes mapped over Chachapoyas ──
    best_overall = summary["best_algorithm_by_mean"]
    fig, ax = plt.subplots(figsize=(9.5, 8.2), dpi=300)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("#fafafa")

    # Fondo de red vial tenue
    for u, v, k, d in G.edges(keys=True, data=True):
        geom = d.get("geometry")
        pts = list(wkt_loads(geom).coords) if geom else [(G.nodes[u]["x"], G.nodes[u]["y"]), (G.nodes[v]["x"], G.nodes[v]["y"])]
        xs, ys = zip(*pts)
        ax.plot(xs, ys, color="#d6d6d6", lw=1.0, zorder=1)

    # Dibujar aristas reales de las mejores rutas del algoritmo líder
    edge_geom_lookup = {}
    for u, v, k, d in G_nav.edges(keys=True, data=True):
        geom = d.get("geometry")
        if geom:
            pts = list(wkt_loads(geom).coords)
            if d.get("synthetic_return"):
                pts = pts[::-1]
            edge_geom_lookup[(u, v)] = pts
        else:
            edge_geom_lookup[(u, v)] = [(G_nav.nodes[u]["x"], G_nav.nodes[u]["y"]), (G_nav.nodes[v]["x"], G_nav.nodes[v]["y"])]

    handles = []
    for s in range(5):
        rinfo = best_routes[(best_overall, s)]
        nodes = rinfo["route_nodes"]
        col = meta[s]["color"]
        for a, b in zip(nodes[:-1], nodes[1:]):
            pts = edge_geom_lookup.get((a, b), [(G_nav.nodes[a]["x"], G_nav.nodes[a]["y"]), (G_nav.nodes[b]["x"], G_nav.nodes[b]["y"])])
            xs, ys = zip(*pts)
            ax.plot(xs, ys, color=col, lw=1.8, alpha=0.72, zorder=3)
        handles.append(
            Line2D([0], [0], color=col, lw=2.5,
                   label=f"Route {s+1:02d} ({meta[s]['placa']}): {rinfo['total_distance_km']:.1f} km ({rinfo['num_trips']} trip{'s' if rinfo['num_trips']>1 else ''})")
        )

    ax.scatter(dx, dy, c="white", edgecolors="black", linewidths=1.8, s=130, marker="s", zorder=7)
    ax.annotate("Municipal Depot", xy=(dx, dy), xytext=(-85, 10), textcoords="offset points",
                fontsize=9, fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="black", lw=0.8), zorder=8)
    handles.append(Line2D([0], [0], marker="s", color="w", markerfacecolor="w", markeredgecolor="k", markersize=8, label="Municipal depot"))
    ax.legend(handles=handles, loc="lower right", fontsize=8.4, frameon=True, facecolor="white", framealpha=0.95)
    ax.set_xlabel("Longitude (°)")
    ax.set_ylabel("Latitude (°)")
    ax.set_title(f"Best Optimized Directed CARP Routes ({best_overall}, Q = {CAPACITY_SERV_M/1000:.0f} km/trip)", fontweight="bold")
    ax.grid(True, alpha=0.25, ls="--")
    ax.set_aspect("equal")
    plt.tight_layout()
    fig.savefig("outputs/fig4_best_routes_map.png", dpi=300, bbox_inches="tight")
    plt.close(fig)


def main():
    t_start = time.perf_counter()
    meta = load_sector_meta()
    G, G_nav, depot, instances = load_all_instances(capacity_m=CAPACITY_SERV_M)

    print("=" * 92)
    print("  BENCHMARK COMPARATIVO DE 5 METAHEURÍSTICAS — DIRECTED CARP (CHACHAPOYAS, 5 SECTORES)")
    print(f"  Algoritmos: {', '.join(ALGO_ORDER)} | Corridas: {N_RUNS} semillas/algoritmo/sector (750 corridas)")
    print(f"  Capacidad Q_serv: {CAPACITY_SERV_M/1000:.1f} km/viaje | Vel: {SPEED_KMH:.1f} km/h | Diésel: {FUEL_L_PER_KM} L/km | CO2: {CO2_KG_PER_L} kg/L")
    print("=" * 92)

    # ── 1. Baseline y Cota Inferior Exacta ──
    baseline = {}
    dcpp_lb = {}
    for s in range(5):
        baseline[s] = solve_greedy_split(instances[s])
        _verify_route(instances[s], baseline[s]["perm"], baseline[s]["total_distance_km"])
        dcpp_lb[s] = solve_dcpp_directed(instances[s])

    print("\n--- Referencias por sector (G_nav dirigido) ---")
    for s in range(5):
        b = baseline[s]
        lb = dcpp_lb[s]
        print(
            f"  S{s} {meta[s]['nombre']:<18} | Serv={b['total_serviced_km']:5.2f} km | "
            f"Voraz-Split={b['total_distance_km']:6.2f} km ({b['num_trips']}v) | "
            f"DCPP-LB={lb['total_distance_km']:6.2f} km"
        )
    print(
        f"  TOTAL CIUDAD          | Serv={sum(b['total_serviced_km'] for b in baseline.values()):5.2f} km | "
        f"Voraz-Split={sum(b['total_distance_km'] for b in baseline.values()):6.2f} km | "
        f"DCPP-LB={sum(lb['total_distance_km'] for lb in dcpp_lb.values()):6.2f} km"
    )

    # ── 2. Ejecución paralela de 750 corridas independientes ──
    tasks = [
        (algo, s, seed)
        for algo in ALGO_ORDER
        for s in range(5)
        for seed in range(1, N_RUNS + 1)
    ]
    n_workers = min(os.cpu_count() or 4, 8)
    print(f"\nEjecutando {len(tasks)} corridas independientes en {n_workers} procesos...")
    raw_runs = {}
    done = 0
    with ProcessPoolExecutor(max_workers=n_workers, initializer=_init_worker) as ex:
        futs = [ex.submit(_run_single, t) for t in tasks]
        for fut in as_completed(futs):
            r = fut.result()
            raw_runs[(r["algorithm"], r["sector"], r["seed"])] = r
            done += 1
            if done % 150 == 0 or done == len(tasks):
                print(f"  Progreso: {done}/{len(tasks)} ({time.perf_counter() - t_start:.1f}s)")

    # ── 3. Verificación estricta de los mejores recorridos de cada (algoritmo, sector) ──
    best_routes = {}
    for a in ALGO_ORDER:
        for s in range(5):
            runs_as = [raw_runs[(a, s, seed)] for seed in range(1, N_RUNS + 1)]
            best_r = min(runs_as, key=lambda r: (r["total_distance_km"], r["seed"]))
            route_nodes, num_trips = _verify_route(instances[s], best_r["perm"], best_r["total_distance_km"])
            best_routes[(a, s)] = {
                **{k: v for k, v in best_r.items() if k not in ("perm", "convergence")},
                "route_nodes": route_nodes,
                "num_trips": num_trips,
            }
    print("\nVerificación topológica y de capacidad: 25/25 mejores rutas 100% válidas (0 aristas faltantes, 0 saltos inválidos).")

    # ── 4. Agregación de métricas (operativas, computacionales, equidad y sostenibilidad) ──
    base_tot_km = sum(baseline[s]["total_distance_km"] for s in range(5))
    base_tot_fuel = sum(baseline[s]["fuel_l"] for s in range(5))
    base_tot_co2 = sum(baseline[s]["co2_kg"] for s in range(5))
    serv_tot_km = sum(baseline[s]["total_serviced_km"] for s in range(5))
    lb_tot_km = sum(dcpp_lb[s]["total_distance_km"] for s in range(5))

    per_sector = {}
    for s in range(5):
        per_sector[str(s)] = {
            "meta": meta[s],
            "serviced_km": baseline[s]["total_serviced_km"],
            "n_arcs": instances[s].m,
            "baseline_voraz": {k: v for k, v in baseline[s].items() if k not in ("perm", "route_nodes", "convergence")},
            "dcpp_lb": {k: v for k, v in dcpp_lb[s].items() if k not in ("route_nodes", "convergence")},
        }
        for a in ALGO_ORDER:
            runs = [raw_runs[(a, s, seed)] for seed in range(1, N_RUNS + 1)]
            dists = np.array([r["total_distance_km"] for r in runs])
            cpus = np.array([r["computation_time_s"] for r in runs])
            trips = np.array([r["num_trips"] for r in runs])
            b_km = baseline[s]["total_distance_km"]
            per_sector[str(s)][a] = {
                "best_km": float(dists.min()),
                "mean_km": float(dists.mean()),
                "median_km": float(np.median(dists)),
                "std_km": float(dists.std(ddof=1)),
                "worst_km": float(dists.max()),
                "mean_deadhead_km": float(dists.mean() - baseline[s]["total_serviced_km"]),
                "mean_redundancy": float(dists.mean() / baseline[s]["total_serviced_km"]),
                "mean_time_h": float(dists.mean() / SPEED_KMH),
                "best_time_h": float(dists.min() / SPEED_KMH),
                "mean_trips": float(trips.mean()),
                "best_trips": int(best_routes[(a, s)]["num_trips"]),
                "mean_fuel_l": float(dists.mean() * FUEL_L_PER_KM),
                "mean_fuel_pen": float(dists.mean() * FUEL_L_PER_KM * FUEL_PEN_PER_L),
                "mean_co2_kg": float(dists.mean() * FUEL_L_PER_KM * CO2_KG_PER_L),
                "reduction_vs_voraz_pct": float(100.0 * (b_km - dists.mean()) / b_km),
                "best_reduction_vs_voraz_pct": float(100.0 * (b_km - dists.min()) / b_km),
                "mean_cpu_s": float(cpus.mean()),
                "std_cpu_s": float(cpus.std(ddof=1)),
            }

    city_summary = {}
    city_seed_matrix = {}
    for a in ALGO_ORDER:
        tot_dists = np.array([
            sum(raw_runs[(a, s, seed)]["total_distance_km"] for s in range(5))
            for seed in range(1, N_RUNS + 1)
        ])
        tot_cpus = np.array([
            sum(raw_runs[(a, s, seed)]["computation_time_s"] for s in range(5))
            for seed in range(1, N_RUNS + 1)
        ])
        city_seed_matrix[a] = tot_dists
        # Equidad entre los 5 sectores (desviación estándar de distancia y horas medias entre sectores)
        sec_means_km = np.array([per_sector[str(s)][a]["mean_km"] for s in range(5)])
        sec_means_h = sec_means_km / SPEED_KMH
        best_sec_sum = sum(per_sector[str(s)][a]["best_km"] for s in range(5))
        best_trips_sum = sum(per_sector[str(s)][a]["best_trips"] for s in range(5))
        shifts_over_8h = int(sum(1 for h in sec_means_h if h > SHIFT_HOURS))
        mean_km = float(tot_dists.mean())
        mean_fuel = mean_km * FUEL_L_PER_KM
        mean_co2 = mean_fuel * CO2_KG_PER_L
        city_summary[a] = {
            "best_run_total_km": float(tot_dists.min()),
            "best_per_sector_sum_km": float(best_sec_sum),
            "mean_total_km": mean_km,
            "median_total_km": float(np.median(tot_dists)),
            "std_total_km": float(tot_dists.std(ddof=1)),
            "worst_total_km": float(tot_dists.max()),
            "mean_deadhead_km": float(mean_km - serv_tot_km),
            "mean_redundancy": float(mean_km / serv_tot_km),
            "mean_time_h": float(mean_km / SPEED_KMH),
            "total_trips_best": int(best_trips_sum),
            "sectors_over_8h_shift": shifts_over_8h,
            "mean_fuel_l_per_cycle": float(mean_fuel),
            "mean_fuel_pen_per_cycle": float(mean_fuel * FUEL_PEN_PER_L),
            "mean_co2_kg_per_cycle": float(mean_co2),
            "co2_saved_kg_per_cycle_vs_voraz": float(base_tot_co2 - mean_co2),
            "co2_saved_t_per_year_6d": float((base_tot_co2 - mean_co2) * 312 / 1000.0),
            "fuel_saved_l_per_year_6d": float((base_tot_fuel - mean_fuel) * 312),
            "fuel_saved_pen_per_year_6d": float((base_tot_fuel - mean_fuel) * FUEL_PEN_PER_L * 312),
            "reduction_vs_voraz_pct": float(100.0 * (base_tot_km - mean_km) / base_tot_km),
            "best_reduction_vs_voraz_pct": float(100.0 * (base_tot_km - best_sec_sum) / base_tot_km),
            "gap_vs_dcpp_lb_pct": float(100.0 * (mean_km - lb_tot_km) / lb_tot_km),
            "inter_sector_dist_std_km": float(sec_means_km.std(ddof=1)),
            "inter_sector_time_std_h": float(sec_means_h.std(ddof=1)),
            "mean_cpu_total_s": float(tot_cpus.mean()),
            "std_cpu_total_s": float(tot_cpus.std(ddof=1)),
        }

    # ── 5. Pruebas estadísticas no paramétricas ──
    # Friedman global sobre las 30 semillas pareadas (distancia total de la ciudad)
    friedman_stat, friedman_p = stats.friedmanchisquare(*[city_seed_matrix[a] for a in ALGO_ORDER])
    kw_stat, kw_p = stats.kruskal(*[city_seed_matrix[a] for a in ALGO_ORDER])

    # Rangos medios de Friedman (1 = mejor, 5 = peor)
    rank_mat = np.zeros((N_RUNS, len(ALGO_ORDER)))
    for i in range(N_RUNS):
        row = [city_seed_matrix[a][i] for a in ALGO_ORDER]
        rank_mat[i] = stats.rankdata(row)
    avg_ranks = {a: float(rank_mat[:, idx].mean()) for idx, a in enumerate(ALGO_ORDER)}

    # Pruebas pareadas de Wilcoxon con corrección de Holm-Bonferroni
    wilcoxon_raw_p = {}
    wilcoxon_stats = {}
    for i in range(len(ALGO_ORDER)):
        for j in range(i + 1, len(ALGO_ORDER)):
            a1, a2 = ALGO_ORDER[i], ALGO_ORDER[j]
            diff = city_seed_matrix[a1] - city_seed_matrix[a2]
            if np.all(np.abs(diff) < 1e-12):
                stat, p = 0.0, 1.0
            else:
                res_w = stats.wilcoxon(city_seed_matrix[a1], city_seed_matrix[a2])
                stat, p = float(res_w.statistic), float(res_w.pvalue)
            key = f"{a1}_vs_{a2}"
            wilcoxon_raw_p[key] = p
            wilcoxon_stats[key] = {
                "statistic": stat,
                "p_raw": p,
                "mean_diff_km": float(diff.mean()),
                "winner": a1 if diff.mean() < 0 else a2,
            }
    wilcoxon_adj = _holm_bonferroni(wilcoxon_raw_p)
    for k, padj in wilcoxon_adj.items():
        wilcoxon_stats[k]["p_holm"] = padj
        wilcoxon_stats[k]["significant_005"] = bool(padj < 0.05)

    # Friedman y Kruskal-Wallis por sector
    sector_tests = {}
    for s in range(5):
        arrays = [np.array([raw_runs[(a, s, seed)]["total_distance_km"] for seed in range(1, N_RUNS + 1)]) for a in ALGO_ORDER]
        fs, fp = stats.friedmanchisquare(*arrays)
        ks, kp = stats.kruskal(*arrays)
        rmat = np.zeros((N_RUNS, len(ALGO_ORDER)))
        for i in range(N_RUNS):
            rmat[i] = stats.rankdata([arrays[idx][i] for idx in range(len(ALGO_ORDER))])
        sector_tests[str(s)] = {
            "friedman_chi2": float(fs),
            "friedman_p": float(fp),
            "kruskal_h": float(ks),
            "kruskal_p": float(kp),
            "avg_ranks": {a: float(rmat[:, idx].mean()) for idx, a in enumerate(ALGO_ORDER)},
        }

    best_by_mean = min(ALGO_ORDER, key=lambda a: city_summary[a]["mean_total_km"])

    summary = {
        "parameters": {
            "n_runs": N_RUNS,
            "capacity_serv_km": CAPACITY_SERV_M / 1000.0,
            "speed_kmh": SPEED_KMH,
            "fuel_l_per_km": FUEL_L_PER_KM,
            "co2_kg_per_l": CO2_KG_PER_L,
            "fuel_pen_per_l": FUEL_PEN_PER_L,
            "shift_hours": SHIFT_HOURS,
            "cycles_per_year_6d": 312,
        },
        "network_totals": {
            "serviced_km": serv_tot_km,
            "voraz_split_km": base_tot_km,
            "voraz_split_time_h": base_tot_km / SPEED_KMH,
            "voraz_split_fuel_l": base_tot_fuel,
            "voraz_split_co2_kg": base_tot_co2,
            "voraz_split_inter_sector_std_km": float(np.std([baseline[s]["total_distance_km"] for s in range(5)], ddof=1)),
            "dcpp_directed_lb_km": lb_tot_km,
        },
        "best_algorithm_by_mean": best_by_mean,
        "city_summary": city_summary,
        "per_sector": per_sector,
        "statistical_tests": {
            "city_friedman_chi2": float(friedman_stat),
            "city_friedman_p": float(friedman_p),
            "city_kruskal_h": float(kw_stat),
            "city_kruskal_p": float(kw_p),
            "city_avg_ranks": avg_ranks,
            "pairwise_wilcoxon_holm": wilcoxon_stats,
            "per_sector": sector_tests,
        },
    }

    # ── 6. Exportar JSON y CSV ──
    os.makedirs("outputs", exist_ok=True)
    with open("outputs/benchmark_metaheuristics.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)

    with open("outputs/benchmark_metaheuristics.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "algorithm", "sector", "route_name", "seed", "total_distance_km",
            "serviced_km", "deadhead_km", "redundancy", "estimated_time_h",
            "num_trips", "fuel_l", "fuel_pen", "co2_kg", "cpu_s",
        ])
        for a in ALGO_ORDER:
            for s in range(5):
                for seed in range(1, N_RUNS + 1):
                    r = raw_runs[(a, s, seed)]
                    writer.writerow([
                        a, s, meta[s]["nombre"], seed,
                        round(r["total_distance_km"], 4), round(r["total_serviced_km"], 4),
                        round(r["deadhead_km"], 4), round(r["redundancy"], 4),
                        round(r["estimated_time_h"], 4), r["num_trips"],
                        round(r["fuel_l"], 4), round(r["fuel_pen"], 2),
                        round(r["co2_kg"], 4), round(r["computation_time_s"], 4),
                    ])

    # ── 7. Generar las 4 figuras científicas (300 DPI) ──
    _generate_figures(G, G_nav, depot, instances, meta, summary, raw_runs, best_routes, baseline, dcpp_lb)

    # ── 8. Imprimir tabla resumen en consola ──
    print("\n" + "=" * 105)
    print("  RESUMEN GLOBAL CIUDAD (5 SECTORES OFICIALES, MEDIA ± DE DE 30 CORRIDAS)")
    print("=" * 105)
    print(f"{'Algoritmo':<12} {'Mejor(km)':>9} {'Media(km)':>9} {'DE(km)':>7} {'Ahorro%':>8} {'Redund':>7} {'Horas':>6} {'CO2(kg)':>8} {'CPU(s)':>7} {'Rango':>6}")
    print("-" * 105)
    print(
        f"{'Voraz-Split':<12} {base_tot_km:>9.2f} {base_tot_km:>9.2f} {'0.00':>7} {'0.0%':>8} "
        f"{base_tot_km/serv_tot_km:>7.3f} {base_tot_km/SPEED_KMH:>6.2f} {base_tot_co2:>8.2f} {'—':>7} {'—':>6}"
    )
    for a in ALGO_ORDER:
        cs = city_summary[a]
        print(
            f"{a:<12} {cs['best_per_sector_sum_km']:>9.2f} {cs['mean_total_km']:>9.2f} {cs['std_total_km']:>7.2f} "
            f"{cs['reduction_vs_voraz_pct']:>7.2f}% {cs['mean_redundancy']:>7.3f} {cs['mean_time_h']:>6.2f} "
            f"{cs['mean_co2_kg_per_cycle']:>8.2f} {cs['mean_cpu_total_s']:>7.2f} {avg_ranks[a]:>6.2f}"
        )
    print(
        f"{'DCPP (LB)':<12} {lb_tot_km:>9.2f} {lb_tot_km:>9.2f} {'0.00':>7} "
        f"{100*(base_tot_km-lb_tot_km)/base_tot_km:>7.2f}% {lb_tot_km/serv_tot_km:>7.3f} "
        f"{lb_tot_km/SPEED_KMH:>6.2f} {lb_tot_km*FUEL_L_PER_KM*CO2_KG_PER_L:>8.2f} {'—':>7} {'—':>6}"
    )
    print("=" * 105)
    print(f"Friedman global: chi2 = {friedman_stat:.3f}, p = {friedman_p:.3e} | Kruskal-Wallis: H = {kw_stat:.3f}, p = {kw_p:.3e}")
    print("\nWilcoxon pareado (Holm-Bonferroni):")
    for k, w in wilcoxon_stats.items():
        sig = "SIG" if w["significant_005"] else "ns "
        print(f"  {k:<16} diff={w['mean_diff_km']:+7.2f} km | p_holm={w['p_holm']:.3e} [{sig}] -> {w['winner']}")

    print(f"\nArchivos generados en {time.perf_counter() - t_start:.1f}s:")
    print("  - outputs/benchmark_metaheuristics.json")
    print("  - outputs/benchmark_metaheuristics.csv")
    print("  - outputs/fig1_official_sectors.png")
    print("  - outputs/fig2_benchmark_comparison.png")
    print("  - outputs/fig3_convergence_curves.png")
    print("  - outputs/fig4_best_routes_map.png")


if __name__ == "__main__":
    main()
