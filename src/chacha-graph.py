"""Descarga la red vial de Chachapoyas y genera un GraphML para investigación.

Ejecutar desde la raíz del repositorio:
    uv run python src/chacha-graph.py

No modifica los grafos corregido, sectorizado ni original del proyecto.
Para usar el grafo OSM original ya descargado, añadir --desde-graphml
 data/grafo_chachapoyas_original.graphml. Sin esta opción requiere conexión
 a Nominatim (geocodificación) y Overpass (calles OSM).
"""

import argparse
import math
import warnings
from pathlib import Path

import city2graph as c2g
import networkx as nx
import osmnx as ox


LUGAR = "Chachapoyas, Amazonas, Peru"
SALIDA = Path("data/grafo_chachapoyas_city2graph.graphml")


def obtener_grafo(radio_m: int, origen: Path | None = None) -> nx.MultiDiGraph:
    """Conserva sentidos, distancias en metros e identificadores OSM."""
    if origen is None:
        ox.settings.use_cache = True
        centro = ox.geocode(LUGAR)
        grafo_osm = ox.graph_from_point(
            centro, dist=radio_m, network_type="drive", retain_all=True, simplify=True
        )
    else:
        grafo_osm = ox.load_graphml(origen)
    nodos, aristas = ox.graph_to_gdfs(grafo_osm, fill_edge_geometry=True)

    # city2graph asigna índices internos; se restituyen los ID de OSM para
    # facilitar la comparación con otras descargas y evitar perder la topología.
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore", message="Geometry is in a geographic CRS.*", category=UserWarning
        )
        grafo = c2g.gdf_to_nx(nodes=nodos, edges=aristas, directed=True, multigraph=True)
    if not isinstance(grafo, nx.MultiDiGraph):
        raise TypeError("city2graph no produjo un MultiDiGraph dirigido")

    ids_osm = {n: str(datos.pop("_original_index")) for n, datos in grafo.nodes(data=True)}
    grafo = nx.relabel_nodes(grafo, ids_osm)
    for _, datos in grafo.nodes(data=True):
        datos.pop("geometry", None)
        datos.pop("pos", None)
        for atributo, valor in list(datos.items()):
            if valor is None or isinstance(valor, float) and math.isnan(valor):
                del datos[atributo]
    for _, _, _, datos in grafo.edges(keys=True, data=True):
        datos.pop("_original_edge_index", None)
        for atributo, valor in list(datos.items()):
            if valor is None or isinstance(valor, float) and math.isnan(valor):
                del datos[atributo]

    if (grafo.number_of_nodes(), grafo.number_of_edges()) != (
        grafo_osm.number_of_nodes(), grafo_osm.number_of_edges()
    ):
        raise RuntimeError("La conversión perdió nodos o aristas de OSM")
    grafo.graph.clear()  # los metadatos internos de city2graph no son GraphML
    grafo.graph.update(
        crs=str(grafo_osm.graph["crs"]),
        fuente="OpenStreetMap (OSMnx y city2graph)",
        lugar=LUGAR,
        origen=str(origen) if origen else "descarga OSM en vivo",
    )
    if origen is None:
        grafo.graph["radio_m"] = radio_m
    return grafo


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--radio", type=int, default=3000, help="Radio de descarga en metros (predeterminado: 3000)")
    parser.add_argument("--salida", type=Path, default=SALIDA, help=f"Archivo GraphML nuevo (predeterminado: {SALIDA})")
    parser.add_argument("--desde-graphml", type=Path, help="Reutiliza un GraphML OSM existente sin descargarlo")
    args = parser.parse_args()
    if args.radio <= 0:
        parser.error("--radio debe ser positivo")
    if args.salida.exists():
        parser.error(f"El archivo ya existe: {args.salida}. Indique otra ruta con --salida")

    if args.desde_graphml is not None and not args.desde_graphml.is_file():
        parser.error(f"No existe el archivo: {args.desde_graphml}")

    if args.desde_graphml is None:
        print(f"Descargando calles transitables de {LUGAR} (radio: {args.radio} m)...")
    else:
        print(f"Leyendo grafo OSM existente: {args.desde_graphml}...")
    grafo = obtener_grafo(args.radio, args.desde_graphml)
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    ox.save_graphml(grafo, args.salida)
    print(f"Guardado: {args.salida} | {grafo.number_of_nodes()} nodos, {grafo.number_of_edges()} aristas dirigidas")
    print("Nota: las direcciones y restricciones de OSM deben verificarse en campo antes de optimizar rutas de camiones.")


if __name__ == "__main__":
    main()
