"""
Exporta los resultados de ruteo a un Excel con varias hojas para Power BI (web/OneDrive).

Cada hoja contiene una tabla de Excel con nombre (Power BI la detecta como tabla):
  resultados  sector x algoritmo (metricas de main.py)
  sectores    dimension de sectores (incluye -1 = acceso al deposito)
  algoritmos  dimension de algoritmos (orden para "Ordenar por columna")
  calles      aristas del grafo corregido con geometria WKT y punto medio
  nodos       nodos con coordenadas y sector
  rutas       secuencia de nodos de cada ruta (algoritmo, sector, paso)
  info        fecha de generacion y parametros

Relaciones sugeridas: sectores[sector] 1-* resultados/calles/nodos/rutas[sector]
                      algoritmos[algoritmo] 1-* resultados/rutas[algoritmo]

Uso: python src/exportar_powerbi.py
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import json
from datetime import datetime

from openpyxl import Workbook
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo
from shapely.wkt import loads as wkt_loads

from _data import _load_data, _DATA_DIR, load_sector_meta
from voraz import voraz
from dcpp import dcpp
from carp_tabu import carp_tabu

_OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "outputs", "powerbi")
OUTPUT_FILE = os.path.join(_OUT_DIR, "rutas_chachapoyas.xlsx")
CARP_MAX_ITER = 150  # mismo valor que main.py
VELOCIDAD_KMH = 5


def _r(x, nd=3):
    return round(float(x), nd)


def _add_sheet(wb, name, headers, rows):
    ws = wb.create_sheet(name)
    ws.append(headers)
    for row in rows:
        ws.append(row)
    ref = f"A1:{get_column_letter(len(headers))}{max(len(rows), 1) + 1}"
    table = Table(displayName=f"t_{name}", ref=ref)
    table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
    ws.add_table(table)
    ws.freeze_panes = "A2"
    for i, h in enumerate(headers, start=1):
        ws.column_dimensions[get_column_letter(i)].width = max(12, len(h) + 2)
    return ws


def main():
    G, _Gu, depot, sector_edges = _load_data()
    with open(os.path.join(_DATA_DIR, "sectores.json")) as f:
        excluded_edges = set(json.load(f).get("excluded_edges", []))

    # ── Algoritmos ──
    algoritmos = [
        ("Voraz", voraz, {}),
        ("DCPP", dcpp, {}),
        ("CARP+Tabú", carp_tabu, {"max_iter": CARP_MAX_ITER}),
    ]
    descripciones = {
        "Voraz": "Greedy: siempre a la arista no servida más cercana (baseline)",
        "DCPP": "Chinese Postman dirigido óptimo (Hungarian + Hierholzer)",
        "CARP+Tabú": "Arc Routing capacitado con búsqueda Tabú (2-opt, relocate)",
    }
    results = {}
    for name, fn, kwargs in algoritmos:
        for s in range(5):
            print(f"  {name} sector {s}...")
            results[(name, s)] = fn(s, **kwargs)

    best = {s: min((n for n, *_ in algoritmos), key=lambda n: results[(n, s)]["total_distance_m"])
            for s in range(5)}

    resultados_rows = []
    for (name, s), r in results.items():
        total_km = r["total_distance_m"] / 1000
        serv_km = r["total_serviced_m"] / 1000
        resultados_rows.append([
            f"{name}-S{s}", s, name, _r(total_km, 4), _r(serv_km, 4), _r(total_km - serv_km, 4),
            _r(r["redundancy"]), _r(r["estimated_time_h"]), _r(r["computation_time_s"], 4),
            len(r["route_nodes"]), "Sí" if best[s] == name else "No",
            r.get("imbalance_units"),
            _r(r["improvement_pct"], 2) if "improvement_pct" in r else None,
        ])

    # ── Sectores ──
    nodes_by_sector = {}
    for n in G.nodes:
        s = G.nodes[n]["sector"]
        nodes_by_sector[s] = nodes_by_sector.get(s, 0) + 1
    with open(os.path.join(_DATA_DIR, "sectores.json"), encoding="utf-8") as f:
        centroids = json.load(f)["centroids"]
    meta = load_sector_meta()
    sectores_rows = [[-1, "Acceso al depósito", nodes_by_sector.get(-1, 0), 0, 0.0, None, None]]
    for s in range(5):
        edges = sector_edges.get(s, [])
        km = sum(G.edges[e]["length"] for e in edges) / 1000
        lon, lat = centroids[s]
        sectores_rows.append([s, meta[s]["nombre"], nodes_by_sector.get(s, 0), len(edges), _r(km, 4), lat, lon])

    # ── Calles ──
    calles_rows = []
    for u, v, k, d in G.edges(keys=True, data=True):
        eid = d.get("edge_id", "")
        s = d.get("sector", G.nodes[u]["sector"])
        geom_wkt = d.get("geometry")
        if geom_wkt:
            mid = wkt_loads(geom_wkt).interpolate(0.5, normalized=True)
            mid_lat, mid_lon = mid.y, mid.x
        else:
            geom_wkt = (f"LINESTRING ({G.nodes[u]['x']} {G.nodes[u]['y']}, "
                        f"{G.nodes[v]['x']} {G.nodes[v]['y']})")
            mid_lat = (G.nodes[u]["y"] + G.nodes[v]["y"]) / 2
            mid_lon = (G.nodes[u]["x"] + G.nodes[v]["x"]) / 2
        excluida = eid in excluded_edges
        calles_rows.append([
            eid, s, str(u), str(v), _r(d["length"], 2), "Sí" if d["oneway"] else "No",
            d.get("highway") or "Sin clasificar", d.get("name") or "Sin nombre",
            mid_lat, mid_lon, geom_wkt,
            "Sí" if excluida else "No",
            "Sí" if (0 <= s <= 4 and not excluida) else "No",
        ])

    # ── Nodos ──
    nodos_rows = [[str(n), G.nodes[n]["sector"], G.nodes[n]["y"], G.nodes[n]["x"],
                   "Sí" if n == depot else "No"] for n in G.nodes]

    # ── Rutas ──
    rutas_rows = []
    for (name, s), r in results.items():
        for paso, n in enumerate(r["route_nodes"]):
            rutas_rows.append([f"{name}-S{s}", s, name, paso, str(n),
                               G.nodes[n]["y"], G.nodes[n]["x"]])

    # ── Excel ──
    wb = Workbook()
    wb.remove(wb.active)
    _add_sheet(wb, "resultados",
               ["ruta_id", "sector", "algoritmo", "distancia_total_km", "distancia_servida_km",
                "distancia_vacio_km", "redundancia", "tiempo_estimado_h", "cpu_s",
                "nodos_en_ruta", "mejor_del_sector", "desbalance_dcpp", "mejora_tabu_pct"],
               resultados_rows)
    _add_sheet(wb, "sectores",
               ["sector", "nombre_sector", "nodos", "calles_a_servir", "km_a_servir",
                "centroide_lat", "centroide_lon"],
               sectores_rows)
    _add_sheet(wb, "algoritmos", ["algoritmo", "orden", "descripcion"],
               [[name, i, descripciones[name]] for i, (name, *_) in enumerate(algoritmos, start=1)])
    _add_sheet(wb, "calles",
               ["edge_id", "sector", "nodo_origen", "nodo_destino", "longitud_m", "sentido_unico",
                "tipo_via", "nombre", "punto_medio_lat", "punto_medio_lon", "geometria_wkt",
                "excluida", "requiere_servicio"],
               calles_rows)
    _add_sheet(wb, "nodos", ["nodo_id", "sector", "lat", "lon", "es_deposito"], nodos_rows)
    _add_sheet(wb, "rutas", ["ruta_id", "sector", "algoritmo", "paso", "nodo_id", "lat", "lon"],
               rutas_rows)
    _add_sheet(wb, "info", ["parametro", "valor"], [
        ["fecha_generacion", datetime.now().strftime("%Y-%m-%d %H:%M:%S")],
        ["grafo", "grafo_chachapoyas_corregido.graphml"],
        ["velocidad_kmh", VELOCIDAD_KMH],
        ["capacidad_carp_km", 30],
        ["iteraciones_tabu", CARP_MAX_ITER],
    ])

    os.makedirs(_OUT_DIR, exist_ok=True)
    wb.save(OUTPUT_FILE)

    print(f"\nExcel generado: {os.path.normpath(OUTPUT_FILE)}")
    for ws in wb.worksheets:
        print(f"  {ws.title:<12} {ws.max_row - 1:>6} filas")


if __name__ == "__main__":
    main()
