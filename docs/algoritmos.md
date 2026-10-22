# Algoritmos de Ruteo para Recolección de Residuos — Chachapoyas

## 1. Datos y Preprocesamiento

El grafo vial se descarga de OpenStreetMap (~846 nodos, 2399 aristas) y pasa por:

- **Corrección manual**: nodos/aristas editados vía editor web interactivo (`editor_grafo_chachapoyas.py`).
- **Deduplicación de aristas**: se eliminan aristas idénticas (misma dirección u→v con múltiples keys) de los 3 archivos GraphML.
- **Exclusión de rutas al depósito**: 4 nodos y 3 aristas marcados como sector −1; representan 7.21 km de vías de tránsito hacia/desde el depósito, no requieren servicio de recolección.
- **Asignación estática de sectores**: el clustering se ejecuta una sola vez; los centroides se guardan en `sectores.json`. Los nodos nuevos se asignan al centroide más cercano por distancia euclidiana.

**Grafo corregido final**: 256 nodos, 646 aristas (dirigido, multigrafo).

**Distribución de sectores**:
| Sector | Nodos | Calles a servir | Kilómetros |
|--------|-------|----------------|------------|
| S0 | 113 | 272 aristas | 32.77 km |
| S1 | 24 | 69 aristas | 19.51 km |
| S2 | 15 | 42 aristas | 11.96 km |
| S3 | 28 | 80 aristas | 20.99 km |
| S4 | 72 | 182 aristas | 26.04 km |
| **Total** | **252** | **645 aristas** | **111.27 km** |

---

## 2. Clustering (Zonificación)

Se usa **K-Means** con `k=5` sobre las coordenadas `(x, y)` de todos los nodos (excluyendo los 4 nodos de acceso al depósito). Luego se aplican ajustes manuales espaciales:

- **S3 → S1**: calles en la zona izquierda-superior de S1 reasignadas.
- **S4 → S2**: calles con coordenada `y` más cercana a S2.
- **S4 → S0**: calles con conexión vial directa a S0.
- **Reparación de nodos aislados**: nodos sin conectividad al resto de su sector se reasignan al sector del vecino más frecuente.

El resultado se guarda en `sectores.json` con centroides fijos y la lista de aristas excluidas. El editor web, los algoritmos y los visores cargan esta asignación estática.

---

## 3. Algoritmos de Ruteo

Los 3 algoritmos reciben un sector (conjunto de aristas a servir) y un nodo depósito común (`af3202cd`), y producen una ruta que empieza y termina en el depósito.

### 3.1 Voraz (Greedy)

**Enfoque**: Construye la ruta incrementalmente.

1. Desde el depósito, viaja al nodo no servido más cercano (Dijkstra con caché de fuente única).
2. Sirve la arista más cercana a la posición actual.
3. Repite hasta servir todas las aristas del sector.
4. Retorna al depósito por la ruta más corta.

**Ventaja**: Simple y rápido (~0.06 s por sector). **Desventaja**: Sin optimización global; redundancia alta (~1.92).

### 3.2 DCPP (Directed Chinese Postman Problem)

**Enfoque**: Solución óptima para el Problema del Cartero Chino en grafos dirigidos.

1. **Subgrafo requerido**: extrae las aristas del sector.
2. **Balanceo**: calcula δ(v) = indeg(v) − outdeg(v) para cada nodo.
3. **Algoritmo Húngaro** (Kuhn-Munkres, O(n³)): empareja nodos sumidero (δ < 0) con nodos fuente (δ > 0) minimizando la distancia total de rebalanceo. **Corrección crítica**: las aristas fantasma se añaden en dirección sink→source (los sumideros necesitan más aristas salientes, las fuentes más entrantes).
4. **Expansión de aristas fantasma**: los caminos más cortos del matching se expanden sobre el grafo no dirigido con penalización (×100) sobre aristas ya servidas para desincentivar reuso del deadhead.
5. **Hierholzer**: circuito Euleriano sobre el grafo balanceado.
6. **Conexión al depósito**: rutas de ida y vuelta por camino más corto.

**Resultado**: Mejor algoritmo en los 5 sectores. Redundancia: 1.501 (promedio de sectores) / 1.526 (ponderada). Distancia total: 169.82 km (21.8% mejor que Voraz).

### 3.3 CARP + Tabu Search

**Enfoque**: Solución al Capacitated Arc Routing Problem con búsqueda Tabú.

1. **Construcción inicial**: secuencia Voraz de aristas requeridas (sin restricción de capacidad).
2. **Búsqueda Tabú** sobre esa secuencia como un único recorrido: 100 vecinos por iteración, 2-opt (inversión de segmento) o relocate (reinserción de arista) elegidos al azar.
   - Memoria Tabú: últimos 75 movimientos (tenure 15 × 5).
   - Criterio de aspiración: acepta movimientos Tabú si mejoran la mejor solución global.
   - Criterio de parada: 80 iteraciones sin mejora o 150 máximo.
3. **Partición en viajes**: la secuencia mejorada se corta en viajes de máximo 30 km (incluyendo el retorno), con ida y vuelta al depósito por camino más corto.
4. **Reproducibilidad**: semilla fija (`random.seed(42)`) y desempates en orden determinista, por lo que el resultado es idéntico en cada ejecución.

**Resultado**: Mejoras modestas en S3 (13.3%) y S2 (4.6%). Tiempo CPU el más elevado (~11 s total).

---

## 4. Resultados Comparativos

Ejecutado con Python 3.10 (`uv run python src/main.py`) en un AMD Ryzen 5 3500U con Arch Linux; velocidad asumida 5 km/h. Las distancias son deterministas; los tiempos de CPU dependen del equipo e incluyen la carga del grafo en cada llamada.

```
==========================================================================================
  RUTEO DE RECOLECCION DE RESIDUOS - CHACHAPOYAS
  Algoritmos: Voraz (Greedy) | DCPP (Min-Cost Flow + Hierholzer) | CARP + Tabu Search
  Velocidad asumida: 5 km/h  |  Capacidad CARP: 30 km por viaje
==========================================================================================

Total calles a servir: 111.27 km en 5 sectores

==========================================================================================
Sector          Algoritmo   Dist(km)   Serv(km)   Redund  Tiempo(h)   CPU(s)
------------------------------------------------------------------------------------------
     0              Voraz      60.07      32.77    1.833      12.01    0.395
     1              Voraz      35.38      19.51    1.814       7.08    0.130
     2              Voraz      29.66      11.96    2.481       5.93    0.113
     3              Voraz      42.22      20.99    2.011       8.44    0.139
     4              Voraz      49.94      26.04    1.917       9.99    0.279
------------------------------------------------------------------------------------------
     0               DCPP      49.44      32.77    1.509       9.89    0.103  imb=45
     1               DCPP      31.38      19.51    1.609       6.28    0.070  imb=3
     2               DCPP      14.62      11.96    1.223       2.92    0.059  imb=7
     3               DCPP      33.60      20.99    1.601       6.72    0.064  imb=11
     4               DCPP      40.78      26.04    1.566       8.16    0.091  imb=21
------------------------------------------------------------------------------------------
     0          CARP+Tabu      59.89      32.77    1.827      11.98    6.170  mej=0.3%
     1          CARP+Tabu      35.03      19.51    1.796       7.01    0.483  mej=1.0%
     2          CARP+Tabu      28.30      11.96    2.367       5.66    0.554  mej=4.6%
     3          CARP+Tabu      36.59      20.99    1.743       7.32    0.933  mej=13.3%
     4          CARP+Tabu      49.94      26.04    1.917       9.99    3.099  mej=0.0%
==========================================================================================

                ALGORITMO    TOT(km) RED.PROM RED.POND  TIEMPO(h)   CPU(s)
------------------------------------------------------------------------------------------
 TOTAL              Voraz     217.27    2.011    1.953      43.45    1.055
 TOTAL               DCPP     169.82    1.501    1.526      33.96    0.387
 TOTAL          CARP+Tabu     209.75    1.930    1.885      41.95   11.238
==========================================================================================
  RED.PROM = promedio simple de los 5 sectores | RED.POND = km totales / km servidos

--- Mejor algoritmo por sector (menor distancia) ---
  Sector 0: DCPP (49.44 km)
  Sector 1: DCPP (31.38 km)
  Sector 2: DCPP (14.62 km)
  Sector 3: DCPP (33.60 km)
  Sector 4: DCPP (40.78 km)
```

---

## 5. Conclusiones

- **DCPP domina en todos los sectores** con 169.82 km totales (21.8% mejor que Voraz, 19.0% mejor que CARP+Tabu) y redundancia 1.501 (promedio de sectores) / 1.526 (ponderada).
- **DCPP es también el más rápido** en CPU (0.39 s total), ~29× más rápido que CARP+Tabu y ~2.7× más rápido que Voraz.
- **CARP+Tabu** (209.75 km) solo mejora significativamente sobre su solución inicial Voraz en S3 (13.3%); en S4 no mejora (0.0%). La búsqueda local 2-opt/relocate tiene poco margen en sectores con calles naturalmente agrupadas.
- **Voraz** es una línea base sólida pero consistentemente superada por DCPP.
- La zonificación K-Means con ajustes manuales produce sectores conexos y balanceados (111.27 km totales).
- La corrección de la dirección de aristas fantasma (sink→source) fue crítica para la validez del DCPP.
- Los visores interactivos (`visor_rutas.html` y `visor_live_sectores.py`) permiten inspeccionar visualmente rutas y sectores.
