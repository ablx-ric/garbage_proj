"""Dibuja la salida directa de city2graph, sin alterar el grafo devuelto.

Desde la raíz del proyecto:
    uv run python src/visualizar_city2graph.py

La fuente es el GraphML OSM original existente; city2graph convierte sus
GeoDataFrames en un MultiDiGraph y lo dibuja con su propio plot_graph.
"""

import argparse
import warnings
from pathlib import Path

import city2graph as c2g
import matplotlib
import osmnx as ox

matplotlib.use("Agg")
import matplotlib.pyplot as plt


ORIGEN = Path("data/grafo_chachapoyas_original.graphml")
SALIDA = Path("outputs/mapa_city2graph_directo.png")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origen", type=Path, default=ORIGEN, help="GraphML OSM de entrada")
    parser.add_argument("--salida", type=Path, default=SALIDA, help="PNG de salida")
    args = parser.parse_args()
    if not args.origen.is_file():
        parser.error(f"No existe: {args.origen}")

    osm = ox.load_graphml(args.origen)
    nodos, aristas = ox.graph_to_gdfs(osm, fill_edge_geometry=True)
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore", message="Geometry is in a geographic CRS.*", category=UserWarning
        )
        grafo = c2g.gdf_to_nx(nodes=nodos, edges=aristas, multigraph=True, directed=True)
    ejes = c2g.plot_graph(graph=grafo)
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    ejes.figure.savefig(args.salida, dpi=180, bbox_inches="tight")
    plt.close(ejes.figure)
    print(f"Salida directa de city2graph: {grafo.number_of_nodes()} nodos, {grafo.number_of_edges()} aristas")
    print(f"Mapa: {args.salida}")


if __name__ == "__main__":
    main()
