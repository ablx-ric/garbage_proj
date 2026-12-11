#!/usr/bin/env python
"""
Zonificación oficial de Chachapoyas a partir del mapa base de rutas RSU
de la Unidad de Residuos Sólidos de la Municipalidad Provincial de Chachapoyas
(URS-MPCH), publicado en la tesis UNTRM (Sopla Mas, 2022, Figura 4).

Georreferencia `docs/mapa-secotes de recoleccion.png` mediante su cuadrícula
UTM Zona 18S (EPSG:32718), segmenta las 5 rutas municipales por firma HSV y
asigna cada arista (y nodo) de `data/grafo_chachapoyas_corregido.graphml` a su
ruta oficial correspondiente, preservando los nodos y aristas excluidos de
acceso al depósito.

Salidas:
  - data/sectores.json (mapeo nodo->sector, arista->sector, metadatos y centroides)
  - data/grafo_chachapoyas_sectorizado.graphml
  - outputs/zonificacion_mapa_oficial.png

Uso: uv run python src/zonificacion_mapa_oficial.py
"""
import json
import os
import sys
from collections import Counter, defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import rgb_to_hsv
from matplotlib.lines import Line2D
import networkx as nx
import numpy as np
from PIL import Image
from pyproj import Transformer
from scipy.ndimage import distance_transform_edt, label as cc_label
from shapely.wkt import loads as wkt_loads

INPUT_GRAPH = "data/grafo_chachapoyas_corregido.graphml"
MAP_PNG = "docs/mapa-secotes de recoleccion.png"
OUTPUT_JSON = "data/sectores.json"
OUTPUT_GRAPH = "data/grafo_chachapoyas_sectorizado.graphml"
OUTPUT_FIGURE = "outputs/zonificacion_mapa_oficial.png"

EXCLUDED_NODES = {
    "af3202cd-3a9f-4a98-bdd0-28e64cac4795",  # Depósito
    "ebde992d-a470-4566-a4b9-3830567e8f78",  # Conector depósito
    "5430646999",
    "635223275",
}

EXCLUDED_EDGES = {
    "d82847bd-8dff-47ef-aad7-212a4d8aea52",
    "81ceeece-6c08-4bd3-9d47-1deca6a3941b",
    "f25eb237-f2ed-49e4-85d7-0f0ac12326f2",
}

DEPOT_ID = "af3202cd-3a9f-4a98-bdd0-28e64cac4795"

# Metadatos oficiales de las 5 rutas de la URS-MPCH (Figura 4, Sopla Mas, 2022)
SECTOR_META = [
    {
        "sector": 0,
        "codigo": "Ruta 01",
        "placa": "EGP-360",
        "nombre": "Ruta 01 (EGP-360)",
        "zona": "Centro-Sur",
        "color": "#5cb836",
    },
    {
        "sector": 1,
        "codigo": "Ruta 02",
        "placa": "EGI-282",
        "nombre": "Ruta 02 (EGI-282)",
        "zona": "Centro-Norte",
        "color": "#c4191e",
    },
    {
        "sector": 2,
        "codigo": "Ruta 03",
        "placa": "EGZ-917",
        "nombre": "Ruta 03 (EGZ-917)",
        "zona": "Norte-Centro y Noroeste",
        "color": "#e5ac36",
    },
    {
        "sector": 3,
        "codigo": "Ruta 04",
        "placa": "EGZ-962",
        "nombre": "Ruta 04 (EGZ-962)",
        "zona": "Periferia Suroeste, Oeste y Sureste",
        "color": "#b02284",
    },
    {
        "sector": 4,
        "codigo": "Ruta 05",
        "placa": "EGX-924",
        "nombre": "Ruta 05 (EGX-924)",
        "zona": "Noreste y tramos complementarios",
        "color": "#2157af",
    },
]

# Calibración UTM 18S (EPSG:32718) -> píxel a partir de las marcas del marco del mapa
# Marcas verificadas en el marco (1229x844 px):
#   X: 181000 E -> 422.5 px,  184000 E -> 905.0 px  (6.2176 m/px)
#   Y: 9312000 N -> 171.0 px, 9309000 N -> 656.5 px (6.1792 m/px)
UTM_X0, PX_X0 = 181000.0, 422.5
UTM_X1, PX_X1 = 184000.0, 905.0
UTM_Y0, PX_Y0 = 9312000.0, 171.0
UTM_Y1, PX_Y1 = 9309000.0, 656.5


def _build_transformer():
    return Transformer.from_crs("EPSG:4326", "EPSG:32718", always_xy=True)


def _lonlat_to_px(transformer, lon, lat):
    e, n = transformer.transform(lon, lat)
    px = PX_X0 + (e - UTM_X0) * (PX_X1 - PX_X0) / (UTM_X1 - UTM_X0)
    py = PX_Y0 + (UTM_Y0 - n) * (PX_Y1 - PX_Y0) / (UTM_Y0 - UTM_Y1)
    return px, py


def _extract_route_distance_maps(img: np.ndarray):
    """Segmenta los píxeles de cada una de las 5 rutas en espacio HSV y calcula
    transformadas de distancia euclidiana (en píxeles) a cada ruta."""
    h, w, _ = img.shape
    hsv = rgb_to_hsv(img / 255.0)
    hue = hsv[:, :, 0] * 360.0
    sat = hsv[:, :, 1]
    val = hsv[:, :, 2]

    # Interior del marco excluyendo caja de leyenda/título y barra de escala
    in_map = np.zeros((h, w), dtype=bool)
    in_map[46:752, 94:1113] = True
    in_map[46:475, 94:360] = False
    in_map[690:752, 500:920] = False

    # Rangos HSV calibrados con las líneas de la leyenda (excluyendo borde turquesa H~165-185)
    raw_masks = {
        0: in_map & (sat > 0.22) & (val > 0.20) & (hue >= 75.0) & (hue <= 140.0),          # Ruta 01 Verde
        1: in_map & (sat > 0.30) & (val > 0.20) & ((hue <= 18.0) | (hue >= 342.0)),       # Ruta 02 Rojo
        2: in_map & (sat > 0.25) & (val > 0.25) & (hue >= 22.0) & (hue <= 65.0),          # Ruta 03 Amarillo-Naranja
        3: in_map & (sat > 0.25) & (val > 0.20) & (hue >= 285.0) & (hue <= 340.0),        # Ruta 04 Magenta
        4: in_map & (sat > 0.25) & (val > 0.20) & (hue >= 200.0) & (hue <= 255.0),        # Ruta 05 Azul
    }

    # Filtrar motas aisladas por antialiasing (< 15 píxeles conexos)
    masks = {}
    for r, m in raw_masks.items():
        labeled, n_feat = cc_label(m)
        if n_feat > 0:
            sizes = np.bincount(labeled.ravel())
            keep = sizes >= 15
            keep[0] = False
            masks[r] = keep[labeled]
        else:
            masks[r] = m

    dist_maps = {r: distance_transform_edt(~m) for r, m in masks.items()}
    return masks, dist_maps


def _sample_edge_coords(G, u, v, data, n_pts=11):
    geom = data.get("geometry")
    fracs = np.linspace(0.15, 0.85, n_pts)
    if geom:
        ls = wkt_loads(geom)
        return [(ls.interpolate(f, normalized=True).x, ls.interpolate(f, normalized=True).y) for f in fracs]
    ux, uy = float(G.nodes[u]["x"]), float(G.nodes[u]["y"])
    vx, vy = float(G.nodes[v]["x"]), float(G.nodes[v]["y"])
    return [(ux + f * (vx - ux), uy + f * (vy - uy)) for f in fracs]


def main():
    if not os.path.exists(INPUT_GRAPH):
        print(f"Error: no se encuentra {INPUT_GRAPH}")
        sys.exit(1)
    if not os.path.exists(MAP_PNG):
        print(f"Error: no se encuentra {MAP_PNG}")
        sys.exit(1)

    img = np.array(Image.open(MAP_PNG).convert("RGB"))
    h, w, _ = img.shape
    print(f"Mapa cargado: {MAP_PNG} ({w}x{h} px)")

    masks, dist_maps = _extract_route_distance_maps(img)
    for r in range(5):
        print(f"  {SECTOR_META[r]['nombre']}: {int(masks[r].sum()):>5} píxeles detectados")

    G = nx.read_graphml(INPUT_GRAPH, node_type=str)
    if not G.is_multigraph():
        G = nx.MultiDiGraph(G)
    print(f"\nGrafo cargado: {G.number_of_nodes()} nodos, {G.number_of_edges()} aristas")

    transformer = _build_transformer()

    # ── 1. Clasificación de aristas (agrupando pares recíprocos u<->v) ──
    undirected_groups = defaultdict(list)
    for u, v, k, d in G.edges(keys=True, data=True):
        eid = d.get("edge_id", f"{u}->{v}:{k}")
        if u in EXCLUDED_NODES or eid in EXCLUDED_EDGES:
            continue
        pair = (min(u, v), max(u, v))
        undirected_groups[pair].append((u, v, k, d, eid))

    edge_sectores = {}
    edge_match_dist_px = {}
    out_of_frame_pairs = []
    node_votes = {n: Counter() for n in G.nodes}

    for pair in sorted(undirected_groups.keys()):
        group = undirected_groups[pair]
        all_coords = []
        for u, v, k, d, _ in group:
            all_coords.extend(_sample_edge_coords(G, u, v, d, n_pts=11))
        lons = np.array([c[0] for c in all_coords])
        lats = np.array([c[1] for c in all_coords])
        pxs_raw, pys_raw = _lonlat_to_px(transformer, lons, lats)
        inside_ratio = float(
            np.mean((pxs_raw >= 94) & (pxs_raw <= 1113) & (pys_raw >= 46) & (pys_raw <= 752))
        )
        pxs = np.clip(np.round(pxs_raw).astype(int), 0, w - 1)
        pys = np.clip(np.round(pys_raw).astype(int), 0, h - 1)

        route_scores = {r: float(np.median(dist_maps[r][pys, pxs])) for r in range(5)}
        best_r = min(range(5), key=lambda r: (route_scores[r], r))

        if inside_ratio < 0.5:
            out_of_frame_pairs.append((pair, best_r, route_scores[best_r]))
            continue

        for u, v, k, d, eid in group:
            edge_sectores[eid] = best_r
            edge_match_dist_px[eid] = route_scores[best_r]
            length = float(d.get("length", 1.0))
            node_votes[u][best_r] += length
            node_votes[v][best_r] += length

    # Propagar sector de calles vecinas a tramos que salen fuera del marco del PNG
    for pair, fallback_r, fallback_d in out_of_frame_pairs:
        group = undirected_groups[pair]
        u0, v0 = pair
        nbr_votes = Counter()
        for end_node in (u0, v0):
            nbr_votes.update(node_votes[end_node])
        best_r = max(range(5), key=lambda r: (nbr_votes[r], -r)) if nbr_votes else fallback_r
        for u, v, k, d, eid in group:
            edge_sectores[eid] = best_r
            edge_match_dist_px[eid] = fallback_d
            length = float(d.get("length", 1.0))
            node_votes[u][best_r] += length
            node_votes[v][best_r] += length

    # Marcar explícitamente aristas excluidas como -1
    for u, v, k, d in G.edges(keys=True, data=True):
        eid = d.get("edge_id", f"{u}->{v}:{k}")
        if eid not in edge_sectores:
            edge_sectores[eid] = -1

    # ── 2. Clasificación de nodos (voto mayoritario ponderado por longitud) ──
    node_sectores = {}
    for n in sorted(G.nodes):
        if n in EXCLUDED_NODES:
            node_sectores[n] = -1
        elif node_votes[n]:
            best_r = max(range(5), key=lambda r: (node_votes[n][r], -r))
            node_sectores[n] = best_r
        else:
            px, py = _lonlat_to_px(transformer, float(G.nodes[n]["x"]), float(G.nodes[n]["y"]))
            px = int(np.clip(round(px), 0, w - 1))
            py = int(np.clip(round(py), 0, h - 1))
            node_sectores[n] = min(range(5), key=lambda r: (dist_maps[r][py, px], r))

    # ── 3. Centroides ponderados por longitud de calle por ruta ──
    centroids = []
    for r in range(5):
        wx, wy, wsum = 0.0, 0.0, 0.0
        for u, v, k, d in G.edges(keys=True, data=True):
            eid = d.get("edge_id", f"{u}->{v}:{k}")
            if edge_sectores.get(eid, -1) != r:
                continue
            length = max(float(d.get("length", 1.0)), 1.0)
            geom = d.get("geometry")
            if geom:
                mid = wkt_loads(geom).interpolate(0.5, normalized=True)
                mx, my = mid.x, mid.y
            else:
                mx = (float(G.nodes[u]["x"]) + float(G.nodes[v]["x"])) / 2.0
                my = (float(G.nodes[u]["y"]) + float(G.nodes[v]["y"])) / 2.0
            wx += mx * length
            wy += my * length
            wsum += length
        centroids.append([wx / wsum, wy / wsum] if wsum > 0 else [0.0, 0.0])

    # ── 4. Estadísticas y reporte ──
    print("\n" + "=" * 86)
    print("  ZONIFICACIÓN OFICIAL URS-MPCH (Sopla Mas, 2022 - Figura 4)")
    print("=" * 86)
    print(f"{'Sec':>3}  {'Ruta oficial':<20} {'Nodos':>5} {'Aristas':>7} {'Long(km)':>9} {'<=50m':>8} {'Comps':>6}")
    print("-" * 86)
    total_edges_serv = 0
    total_km_serv = 0.0
    total_near = 0
    for r in range(5):
        r_edges = [
            (u, v, k, d)
            for u, v, k, d in G.edges(keys=True, data=True)
            if edge_sectores.get(d.get("edge_id", ""), -1) == r
        ]
        r_nodes = [n for n, s in node_sectores.items() if s == r]
        km = sum(float(d.get("length", 0.0)) for _, _, _, d in r_edges) / 1000.0
        near = sum(1 for _, _, _, d in r_edges if edge_match_dist_px.get(d.get("edge_id", ""), 999) <= 8.0)
        # Componentes conexas de las aristas requeridas del sector
        sub = nx.Graph()
        for u, v, _, _ in r_edges:
            sub.add_edge(u, v)
        n_comps = nx.number_connected_components(sub) if sub.number_of_nodes() > 0 else 0
        total_edges_serv += len(r_edges)
        total_km_serv += km
        total_near += near
        pct_near = 100.0 * near / len(r_edges) if r_edges else 0.0
        print(
            f" S{r}  {SECTOR_META[r]['nombre']:<20} {len(r_nodes):>5} {len(r_edges):>7} "
            f"{km:>9.2f} {pct_near:>7.1f}% {n_comps:>6}"
        )
    print("-" * 86)
    pct_tot = 100.0 * total_near / total_edges_serv if total_edges_serv else 0.0
    print(
        f"TOT  {'5 Rutas Oficiales':<20} {sum(1 for s in node_sectores.values() if s >= 0):>5} "
        f"{total_edges_serv:>7} {total_km_serv:>9.2f} {pct_tot:>7.1f}%"
    )
    print("=" * 86)

    # ── 5. Asignar atributos en el grafo sectorizado ──
    for n in G.nodes:
        G.nodes[n]["sector"] = str(int(node_sectores[n]))
    for u, v, k, d in G.edges(keys=True, data=True):
        eid = d.get("edge_id", f"{u}->{v}:{k}")
        G.edges[u, v, k]["sector"] = str(int(edge_sectores.get(eid, -1)))

    # ── 6. Exportar data/sectores.json ──
    payload = {
        "source": "docs/mapa-secotes de recoleccion.png (Sopla Mas, 2022 - URS-MPCH, UTM 18S EPSG:32718)",
        "method": "georeferenced_official_routes_edge_level",
        "sector_meta": SECTOR_META,
        "sectores": {n: int(node_sectores[n]) for n in sorted(G.nodes)},
        "edge_sectores": {eid: int(s) for eid, s in sorted(edge_sectores.items())},
        "centroids": centroids,
        "excluded": sorted(EXCLUDED_NODES),
        "excluded_edges": sorted(EXCLUDED_EDGES),
    }
    with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    print(f"\nExportado: {OUTPUT_JSON} ({len(node_sectores)} nodos, {len(edge_sectores)} aristas)")

    # ── 7. Exportar data/grafo_chachapoyas_sectorizado.graphml ──
    for n in G.nodes:
        for attr, val in list(G.nodes[n].items()):
            if isinstance(val, bool):
                G.nodes[n][attr] = str(val).lower()
            elif isinstance(val, (int, float)) and attr != "sector":
                G.nodes[n][attr] = str(val)
    G.graph["node_default"] = {}
    G.graph["edge_default"] = {}

    tmp_path = OUTPUT_GRAPH + ".tmp"
    try:
        nx.write_graphml(G, tmp_path)
        os.replace(tmp_path, OUTPUT_GRAPH)
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise
    print(f"Exportado: {OUTPUT_GRAPH} ({os.path.getsize(OUTPUT_GRAPH) / 1024:.0f} KB)")

    # ── 8. Figura comparativa de publicación ──
    fig, axes = plt.subplots(1, 2, figsize=(16, 7.5), dpi=220)
    fig.patch.set_facecolor("white")

    # Panel (a): Mapa base URS-MPCH (Sopla Mas, 2022) con grafo superpuesto
    ax0 = axes[0]
    ax0.imshow(img)
    for u, v, k, d in G.edges(keys=True, data=True):
        eid = d.get("edge_id", "")
        s = edge_sectores.get(eid, -1)
        geom = d.get("geometry")
        pts = list(wkt_loads(geom).coords) if geom else [
            (float(G.nodes[u]["x"]), float(G.nodes[u]["y"])),
            (float(G.nodes[v]["x"]), float(G.nodes[v]["y"])),
        ]
        pxs, pys = _lonlat_to_px(transformer, np.array([p[0] for p in pts]), np.array([p[1] for p in pts]))
        color = SECTOR_META[s]["color"] if s >= 0 else "#666666"
        ax0.plot(pxs, pys, color=color, lw=1.7 if s >= 0 else 1.2, alpha=0.85, linestyle="-" if s >= 0 else "--")
    ax0.set_xlim(91, 1116)
    ax0.set_ylim(755, 43)
    ax0.set_title("(a) Georreferenciación sobre el mapa oficial URS-MPCH", fontsize=12, fontweight="bold")
    ax0.axis("off")

    # Panel (b): Grafo vial sectorizado en coordenadas WGS84
    ax1 = axes[1]
    ax1.set_facecolor("#fafafa")
    sector_kms = defaultdict(float)
    for u, v, k, d in G.edges(keys=True, data=True):
        eid = d.get("edge_id", "")
        s = edge_sectores.get(eid, -1)
        geom = d.get("geometry")
        pts = list(wkt_loads(geom).coords) if geom else [
            (float(G.nodes[u]["x"]), float(G.nodes[u]["y"])),
            (float(G.nodes[v]["x"]), float(G.nodes[v]["y"])),
        ]
        xs, ys = zip(*pts)
        if s >= 0:
            sector_kms[s] += float(d.get("length", 0.0)) / 1000.0
            ax1.plot(xs, ys, color=SECTOR_META[s]["color"], lw=2.0, alpha=0.9, zorder=3)
        else:
            ax1.plot(xs, ys, color="#888888", lw=1.4, linestyle="--", alpha=0.7, zorder=2)

    dx, dy = float(G.nodes[DEPOT_ID]["x"]), float(G.nodes[DEPOT_ID]["y"])
    ax1.scatter(dx, dy, c="white", edgecolors="black", linewidths=1.8, s=120, marker="s", zorder=6)
    ax1.annotate(
        "Depósito",
        xy=(dx, dy),
        xytext=(-52, 10),
        textcoords="offset points",
        fontsize=9,
        fontweight="bold",
        bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="black", lw=0.8),
        zorder=7,
    )

    handles = [
        Line2D(
            [0], [0], color=SECTOR_META[r]["color"], lw=2.6,
            label=f"{SECTOR_META[r]['nombre']} — {sector_kms[r]:.1f} km",
        )
        for r in range(5)
    ]
    handles.append(Line2D([0], [0], color="#888888", lw=1.6, linestyle="--", label="Acceso al depósito (excluido)"))
    handles.append(Line2D([0], [0], marker="s", color="w", markerfacecolor="w", markeredgecolor="k", markersize=8, label="Depósito municipal"))

    ax1.legend(handles=handles, loc="lower right", fontsize=8.5, frameon=True, facecolor="white", framealpha=0.95)
    ax1.set_xlabel("Longitud (°)", fontsize=10)
    ax1.set_ylabel("Latitud (°)", fontsize=10)
    ax1.set_title("(b) Red vial dirigida sectorizada (5 rutas oficiales, 111.27 km)", fontsize=12, fontweight="bold")
    ax1.grid(True, alpha=0.25, linestyle="--")
    ax1.set_aspect("equal")

    plt.tight_layout()
    os.makedirs(os.path.dirname(OUTPUT_FIGURE), exist_ok=True)
    fig.savefig(OUTPUT_FIGURE, dpi=220, bbox_inches="tight")
    plt.close(fig)
    print(f"Figura guardada: {OUTPUT_FIGURE}")


if __name__ == "__main__":
    main()
