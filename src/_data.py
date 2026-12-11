import json, os
import networkx as nx
import numpy as np
from collections import defaultdict

_DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")


_DEFAULT_SECTOR_META = [
    {"sector": 0, "codigo": "Ruta 01", "placa": "EGP-360", "nombre": "Ruta 01 (EGP-360)", "zona": "Centro-Sur", "color": "#5cb836"},
    {"sector": 1, "codigo": "Ruta 02", "placa": "EGI-282", "nombre": "Ruta 02 (EGI-282)", "zona": "Centro-Norte", "color": "#c4191e"},
    {"sector": 2, "codigo": "Ruta 03", "placa": "EGZ-917", "nombre": "Ruta 03 (EGZ-917)", "zona": "Norte-Centro y Noroeste", "color": "#e5ac36"},
    {"sector": 3, "codigo": "Ruta 04", "placa": "EGZ-962", "nombre": "Ruta 04 (EGZ-962)", "zona": "Periferia Suroeste, Oeste y Sureste", "color": "#b02284"},
    {"sector": 4, "codigo": "Ruta 05", "placa": "EGX-924", "nombre": "Ruta 05 (EGX-924)", "zona": "Noreste y tramos complementarios", "color": "#2157af"},
]


def load_sector_meta():
    """Retorna la lista ordenada de metadatos de los 5 sectores oficiales."""
    with open(os.path.join(_DATA_DIR, "sectores.json"), encoding="utf-8") as f:
        si = json.load(f)
    return si.get("sector_meta", _DEFAULT_SECTOR_META)


def _load_data():
    with open(os.path.join(_DATA_DIR, "sectores.json"), encoding="utf-8") as f:
        si = json.load(f)
    static_sectores = si["sectores"]
    edge_sectores = si.get("edge_sectores", {})
    centroids = np.array(si["centroids"])

    G = nx.read_graphml(os.path.join(_DATA_DIR, "grafo_chachapoyas_corregido.graphml"), node_type=str)
    if not G.is_multigraph():
        G = nx.MultiDiGraph(G)
    for n in G.nodes:
        G.nodes[n]["x"] = float(G.nodes[n]["x"])
        G.nodes[n]["y"] = float(G.nodes[n]["y"])
        if n in static_sectores:
            G.nodes[n]["sector"] = static_sectores[n]
        else:
            xn, yn = G.nodes[n]["x"], G.nodes[n]["y"]
            d = np.sum((centroids - np.array([xn, yn]))**2, axis=1)
            G.nodes[n]["sector"] = int(np.argmin(d))
    for u, v, k in G.edges(keys=True):
        G.edges[u, v, k]["length"] = float(G.edges[u, v, k].get("length", 0))
        G.edges[u, v, k]["oneway"] = str(G.edges[u, v, k].get("oneway", "false")).lower() == "true"

    depot = "af3202cd-3a9f-4a98-bdd0-28e64cac4795"
    Gu = G.to_undirected()

    excluded_edges = set(si.get("excluded_edges", []))

    sector_edges = defaultdict(list)
    for u, v, k in G.edges(keys=True):
        eid = G.edges[u, v, k].get("edge_id", "")
        if edge_sectores and eid in edge_sectores:
            s = int(edge_sectores[eid])
        else:
            s = G.nodes[u].get("sector", -1)
        G.edges[u, v, k]["sector"] = s
        if 0 <= s <= 4 and eid not in excluded_edges:
            sector_edges[s].append((u, v, k))

    return G, Gu, depot, dict(sector_edges)
