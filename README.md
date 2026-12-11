# Garbage Route Optimization - Chachapoyas

Optimización de rutas de recolección de residuos sólidos para la ciudad de Chachapoyas, Amazonas, Perú, utilizando algoritmos de ruteo sobre grafos dirigidos.

---

## Flujo de ejecución de scripts

```
1. grafo_chachapoyas.py        Descarga la red vial de OSM
         |
2. editor_grafo_chachapoyas.py Edita/corrige el grafo manualmente
         |
3. dedup_edges.py              Elimina aristas duplicadas
         |
4. zonificacion_kmeans.py      Divide la ciudad en 5 sectores (K-Means)
         |
5. main.py                     Ejecuta los 3 algoritmos de ruteo y compara
    ├── voraz.py               Algoritmo Greedy (baseline)
    ├── dcpp.py                Chinese Postman Problem óptimo
    └── carp_tabu.py           CARP + Búsqueda Tabú
         |
6. visor_rutas.py              Genera visor HTML interactivo con animación
         |
7. exportar_powerbi.py         Exporta resultados a Excel para Power BI
         |
8. dashboard.py                Dashboard Streamlit sobre ese mismo Excel
```

---

## Scripts y funcionalidades

### 1. `src/grafo_chachapoyas.py`
Descarga la red vial de Chachapoyas desde OpenStreetMap usando OSMnx.
- **Input:** Coordenadas de Chachapoyas (hardcoded)
- **Output:** `data/grafo_chachapoyas_original.graphml`
- **Parámetros:** Radio 3 km, tipo `drive`, simplificación automática
- **Uso:** `python src/grafo_chachapoyas.py`

### 2. `src/editor_grafo_chachapoyas.py`
Editor web interactivo del grafo vial (servidor HTTP propio, sin Flask).
- **Carga:** `data/grafo_chachapoyas_corregido.graphml` (o crea copia del original)
- **Output:** `data/grafo_chachapoyas_corregido.graphml` + backup automático en `backups/`
- **Funcionalidades:**
  - Visualización del grafo sobre OpenStreetMap + Leaflet.js
  - Crear/eliminar/mover nodos (drag & drop)
  - Crear/eliminar/dividir aristas
  - Agregar puntos de control a geometrías
  - Cambiar dirección de aristas (ida/vuelta/doble sentido)
  - Simplificar nodos de grado 2 (bypass)
  - Restaurar nodos/aristas eliminados (papelera)
  - Validación topológica del grafo
  - Guardado atómico con respaldo
- **Uso:** `python src/editor_grafo_chachapoyas.py` → abre `http://localhost:8000`

### 3. `src/dedup_edges.py`
Elimina aristas paralelas duplicadas (mismo par u→v con múltiples keys) de los 3 archivos GraphML.
- **Input:** `data/grafo_chachapoyas_{original,corregido,sectorizado}.graphml`
- **Uso:** `python src/dedup_edges.py`

### 4. `src/zonificacion_kmeans.py`
Divide el grafo en 5 sectores operativos usando K-Means sobre coordenadas de nodos.
- **Input:** `data/grafo_chachapoyas_corregido.graphml`
- **Output:**
  - `data/grafo_chachapoyas_sectorizado.graphml` (grafo con atributo `sector` por nodo)
  - `data/sectores.json` (asignación estática nodo→sector + centroides)
  - `outputs/zonificacion_kmeans.png` (visualización con fronteras Voronoi)
- **Funcionalidades:**
  - K-Means con k=5 y `random_state=42` (determinístico)
  - Ajustes manuales espaciales (S3→S1, S4→S2, S4→S0 por cercanía y conectividad vial)
  - Reparación de nodos aislados (re-asignación al sector vecino más frecuente)
  - Nodos excluidos (depósito y conector) marcados como sector -1
  - Ejecución estática: carga centroides guardados sin re-clusterizar
  - Flag `--recluster` para forzar nuevo K-Means
- **Uso:** `python src/zonificacion_kmeans.py` o `python src/zonificacion_kmeans.py --recluster`

### 5. `src/visor_live_sectores.py`
Visor web interactivo en vivo de los sectores (servidor HTTP propio).
- **Carga:** `data/grafo_chachapoyas_sectorizado.graphml` (fallback a `corregido`)
- **Funcionalidades:**
  - Mapa Leaflet.js con nodos y aristas coloreados por sector
  - Leyenda interactiva: click en un sector para ocultarlo/mostrarlo
  - Click en nodo: muestra ID, sector, coordenadas (con botón copiar)
  - Click en arista: muestra ID, sector, longitud, dirección, extremos (con botón copiar)
  - Recarga de datos vía API `/api/sectors` (solo recargar navegador)
- **Uso:** `python src/visor_live_sectores.py` → abre `http://localhost:8000`

### 6. `src/main.py`
Orquestador principal. Ejecuta los 3 algoritmos sobre los 5 sectores y muestra tabla comparativa.
- **Input:** `data/grafo_chachapoyas_corregido.graphml` + `data/sectores.json`
- **Output:** Tabla en consola con distancias, redundancia, tiempo estimado y CPU
- **Algoritmos:**
  - **Voraz (Greedy):** Ruta incremental, siempre a la arista no servida más cercana
  - **DCPP:** Chinese Postman Problem óptimo (Hungarian + Hierholzer)
  - **CARP + Tabú:** Capacitated Arc Routing Problem con búsqueda Tabú (2-opt, relocate) sobre la secuencia Voraz, luego partida en viajes de 30 km
- **Uso:** `python src/main.py`
- **Modo detallado:** ejecutar `main_detailed()` para ver ruta completa de un algoritmo/sector

### 7. `src/visor_rutas.py`
Genera un visor HTML interactivo con las rutas DCPP de los 5 sectores y animación del carrito en Sector 2.
- **Output:** `outputs/visor_rutas.html`
- **Funcionalidades:**
  - Mapa Leaflet.js con rutas de los 5 sectores en colores distintivos
  - Animación del carrito recorriendo el circuito Euleriano del Sector 2
  - Retorno al depósito vía Dijkstra (implementación scratch) con animación
  - Controles: Play/Pause, Reset, Velocidad ajustable
  - Leyenda con distancias por sector
  - Cálculo DCPP completo embebido en el HTML generado
- **Uso:** `python -m src.visor_rutas`

### 8. `src/_data.py`
Módulo compartido de carga de datos. Usado por voraz.py, dcpp.py y carp_tabu.py.
- Carga el grafo corregido, asigna sectores desde `sectores.json`
- Prepara: `G` (dirigido), `Gu` (no dirigido), `depot`, `sector_edges`
- Las rutas son absolutas respecto al directorio del script

### 9. `src/dijkstra.py`
Implementación desde cero del algoritmo de Dijkstra con heap binario.
- Funciones: `dijkstra()`, `shortest_path()`, `build_adjacency()`
- Usado por `visor_rutas.py` para el retorno al depósito

### 10. `src/exportar_powerbi.py`
Ejecuta los 3 algoritmos sobre los 5 sectores y exporta todo a un Excel con varias hojas para Power BI (pensado para guardarlo en OneDrive y conectarlo desde Power BI web).
- **Output:** `outputs/powerbi/rutas_chachapoyas.xlsx`
- **Hojas (cada una es una tabla de Excel `t_<hoja>`):** `resultados` (sector × algoritmo), `sectores` (incluye -1 = acceso al depósito), `algoritmos`, `calles` (geometría WKT + punto medio), `nodos`, `rutas` (secuencia de nodos por ruta), `info`
- **Relaciones sugeridas:** `sectores[sector]` 1→* `resultados`, `calles`, `nodos`, `rutas`; `algoritmos[algoritmo]` 1→* `resultados`, `rutas`
- **Uso:** `python src/exportar_powerbi.py`

### 11. `src/dashboard.py`
Dashboard web con Streamlit para la toma de decisiones municipales (alternativa local al reporte de Power BI). Lee el mismo Excel de `exportar_powerbi.py`, así ambos muestran las mismas cifras. Diseñado según `docs/Diseno_de_dashboards.pptx` para el nivel estratégico:
- **Audiencia:** autoridades municipales sin formación técnica. La pregunta central no es qué algoritmo gana, sino **cuánto puede ahorrar la municipalidad planificando sus rutas**.
- **Lenguaje:** "ruta planificada" (el método con menor recorrido, hoy DCPP) frente a "ruta sin planificar" (Voraz, como referencia); los sectores S0–S4 se muestran como Zona 1–5.
- **Resumen:** titular con el ahorro anual estimado y 4 KPIs: ahorro en soles, km menos al año, horas liberadas y zonas que exceden un turno de 8 h.
- **Contexto:** al centro, mapa de las zonas coloreadas por ahorro (escala de un tono, la zona con más ahorro resaltada) y barras de ahorro por zona; a la derecha, horas por zona frente al turno (en ámbar las que lo superan).
- **Respaldo técnico (plegado):** comparación de los 3 métodos, mapa de la ruta planificada con calles repetidas y resultados por zona con descarga del Excel.
- **Supuestos de costo (barra lateral, editables):** costo por km (combustible y mantenimiento), costo por hora de cuadrilla y vueltas a la ciudad por semana. Los valores por defecto (S/ 2.50/km, S/ 40/h, 6 vueltas/semana) son **referenciales** y deben reemplazarse con los costos reales de la municipalidad. El turno de 8 h (`TURNO_H`) también es un supuesto.
- **Uso:** `streamlit run src/dashboard.py` → abre `http://localhost:8501`

---

## Archivos de datos

| Archivo | Descripción |
|---------|-------------|
| `data/grafo_chachapoyas_original.graphml` | Red vial original de OSM (~846 nodos, 2389 aristas) |
| `data/grafo_chachapoyas_corregido.graphml` | Grafo corregido/limpiado manualmente (~256 nodos, 646 aristas) |
| `data/grafo_chachapoyas_sectorizado.graphml` | Grafo con asignación de sectores por nodo |
| `data/sectores.json` | Mapa estático nodo→sector + coordenadas de centroides |
| `outputs/visor_rutas.html` | Visor interactivo de rutas generado |
| `outputs/zonificacion_kmeans.png` | Visualización de la zonificación K-Means |
| `cache/` | Caché de solicitudes OSMnx |

---

## Resultados comparativos (3 algoritmos × 5 sectores)

```
                           TOTAL(km)  RED.PROM  RED.POND   TIEMPO(h)   CPU(s)
Voraz                       217.27     2.011     1.953      43.45      1.055
DCPP (óptimo)               169.82     1.501     1.526      33.96      0.387
CARP + Tabú                 209.75     1.930     1.885      41.95     11.238
```

DCPP es el mejor algoritmo en todos los sectores (21.8% mejor que Voraz, 19.0% mejor que CARP + Tabú).

- `RED.PROM`: promedio simple de la redundancia de los 5 sectores. `RED.POND`: km totales / km servidos.
- Las distancias son deterministas (mismo resultado en cada ejecución). Los tiempos de CPU dependen del equipo (aquí, AMD Ryzen 5 3500U) e incluyen la carga del grafo.

---

## Requisitos

- Python >= 3.10
- Dependencias: `networkx`, `numpy`, `osmnx`, `scikit-learn`, `matplotlib`, `shapely`, `pyproj`, `openpyxl`, `streamlit`
- Instalación: `uv sync` o `pip install -e .`
