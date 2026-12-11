# Auditoría Integral del Proyecto y Manuscrito (*MDPI Sustainability*) — Ruteo de Recolección de Residuos Sólidos en Chachapoyas

**Repositorio principal auditado:** `/home/abelwatt/Projects/garbage_proj` (rama activa `fix/carp-determinista-powerbi` con cambios locales no confirmados) y worktree activo (`city_model_sectors_audit`).  
**Documentos auditados:** [manuscrito_chachapoyas_sustainability.docx](./manuscrito_chachapoyas_sustainability.docx), [tesis_utrm.pdf](./garbage-references/tesis_utrm.pdf) y [mapa-sectores de recoleccion.png](./mapa-sectores%20de%20recoleccion.png).

---

## 0. Resumen Ejecutivo y Clasificación de Hallazgos

El proyecto posee una **base conceptual valiosa y publicable** (formulación orientada a arcos con partición exacta *Split* de Prins sobre una red vial andina real, georreferenciada con las 5 rutas municipales de la URS-MPCH y evaluación estadística de 750 corridas). Sin embargo, la auditoría cruzada entre **código, grafos, mapa municipal, literatura primaria y manuscrito `.docx`** identificó **10 hallazgos críticos/mayores** que un revisor especializado de *Sustainability* (MDPI) detectaría de inmediato y que causarían rechazo o revisión mayor severa si no se corrigen antes del envío.

| ID | Severidad | Categoría | Hallazgo resumido |
|---|---|---|---|
| **H-01** | **CRÍTICO** | Modelo de ciudad / Grafo | El grafo curado ([grafo_chachapoyas_corregido.graphml](../data/grafo_chachapoyas_corregido.graphml)) **perdió el 47.0 % de la Ruta 05 (`EGX-924`)** —casi toda la malla vial transitable del noreste (Santo Toribio de Mogrovejo / San Carlos)— que **sí existe al 100 %** en [grafo_chachapoyas_original.graphml](../data/grafo_chachapoyas_original.graphml). |
| **H-02** | **CRÍTICO** | Sectorización HSV | La segmentación HSV en [zonificacion_mapa_oficial.py](../src/zonificacion_mapa_oficial.py#L139-L145) confunde la mezcla de píxeles **Rojo (`Ruta 02`) + Verde (`Ruta 01`) = Amarillo/Naranja (`Ruta 03`)** en pleno centro histórico (Av. Libertad y Jr. Ayacucho), creando **bolsones artificiales de 100 m** e inflando las "7 componentes conexas" reportadas en la Tabla 1 y Discusión. |
| **H-03** | **CRÍTICO** | Métodos (`HFPSO` y `POA`) | En [metaheuristics_carp.py](../src/metaheuristics_carp.py#L906), el ruido inicial $\mathcal{N}(0, 0.03)$ sobre claves espaciadas $\Delta k \approx 0.0057$ destruye los tours voraces iniciales (subiendo de ~39 km a ~92 km en Ruta 02 y ~502 km en ciudad), y los operadores continuos de enjambre mejoran la solución **0 de 20 iteraciones**; el 100 % de la mejora proviene únicamente de `fast_local_search` cada 2 iteraciones (escalera visible en Figura 4 y estancamiento plano tras la iteración 8). |
| **H-04** | **CRÍTICO** | Fidelidad algorítmica (`SR-1`) | El manuscrito afirma implementar la codificación **SR-1** de Pham & Van Tran [10] (Ai & Kachitvichyanukul, 2009: vector de $n+2m$ dimensiones con puntos de referencia cartesianos de vehículos), pero [metaheuristics_carp.py](../src/metaheuristics_carp.py#L1061) usa exactamente el mismo `_keys_to_perm` (`np.argsort` 1D) que `HFPSO`, y llama erróneamente *"elite SR-1 local polish"* a `fast_local_search`. |
| **H-05** | **CRÍTICO** | Cota inferior `DCPP-LB` | En sectores desconexos (Rutas 03, 04 y 05), el problema sin capacidad es el **Directed Rural Postman Problem (DRPP, NP-hard)**, no DCPP. En la **Ruta 05**, las 5 metaheurísticas con capacidad alcanzan **30.71 km**, superando por **1.46 km** a la supuesta "cota inferior exacta" `dcpp_lb` (**32.17 km**, brecha negativa de $-4.5\%$). |
| **H-06** | **CRÍTICO** | Formato MDPI / Citas | Las referencias en el texto **no están numeradas por orden de aparición**: la secuencia real es `[1], [2], [3], [9], [10], [11], [12], [4], [5], [13], [14], [6], [7], [8], [15]`. MDPI rechaza automáticamente envíos con numeración fuera de secuencia. |
| **H-07** | **CRÍTICO** | Formato Word / Ecuaciones | El `.docx` inserta sintaxis cruda tipo LaTeX/ASCII como texto plano (`Σ_{t=i+1}^{j}`, `V_{m_s}`, `Q_serv`, `G_nav`, `τ_{ij}`, `[0, 1]^m`, `CO2`) en lugar de objetos matemáticos OMML (`<m:oMath>`) o subíndices/superíndices reales de Word. |
| **H-08** | **MAYOR** | Modelo físico y demanda | (a) Las 231 calles de doble sentido (`45.73 km` físicos) se modelan como **462 arcos requeridos** (`91.45 km`), obligando al camión a recolectar dos veces cada calle angosta (Directed CARP vs. **Mixed CARP**). (b) La densidad `0.45 t/km × 111.27 km = 50.07 t/ciclo` triplica la generación diaria real de Chachapoyas (**17.5 t/día** documentada en Sopla Mas [7]). (c) La **Ruta 05 opera 3 días/semana** (156 ciclos/año, turno partido) y las **Rutas 03–04 son de recolección selectiva**, no 6 ciclos/semana homogéneos como asume el cálculo anual. |
| **H-09** | **MAYOR** | Bibliografía y respaldo | Solo hay **15 referencias** (insuficiente para un *Article* en *Sustainability*); **Prins (2004) / Lacomme et al. (2004)** se nombra 11 veces y define la Ecuación (1) **sin estar en Referencias**; y 3 datos clave están mal atribuidos (`60%–85%` y `9 t` atribuidos a [2]; `2.68 kg CO2/L` atribuido a [5]). |
| **H-10** | **MAYOR** | Código / Reproducibilidad | (a) Bug `FileNotFoundError` en [zonificacion_mapa_oficial.py](../src/zonificacion_mapa_oficial.py#L38) y [benchmark_metaheuristics.py](../src/benchmark_metaheuristics.py#L133) por typo `mapa-secotes de recoleccion.png`. (b) Coexisten dos pipelines incompatibles en `src/`: el nuevo dirigido (`G_nav`, 5 metaheurísticas) y el antiguo no dirigido (`Gu`, `main.py` / `dashboard.py` / `visor_rutas.py` que violan sentidos viales). |

---

## 1. ¿Dónde Ver el Grafo Ya Sectorizado (según `tesis_utrm.pdf` y `mapa-sectores de recoleccion.png`)?

> [!IMPORTANT]
> Todos los archivos actualizados con la sectorización oficial de las 5 rutas municipales (Figura 4 de [tesis_utrm.pdf](./garbage-references/tesis_utrm.pdf) y [mapa-sectores de recoleccion.png](./mapa-sectores%20de%20recoleccion.png)) se encuentran como cambios locales en tu directorio principal `/home/abelwatt/Projects/garbage_proj` (rama `fix/carp-determinista-powerbi`), **no** en ramas antiguas sin esos commits. Ejecuta siempre los comandos desde `/home/abelwatt/Projects/garbage_proj`.

Actualmente tienes **5 formas directas** de visualizar e inspeccionar el grafo ya sectorizado con las 5 rutas oficiales (`Ruta 01 EGP-360`, `Ruta 02 EGI-282`, `Ruta 03 EGZ-917`, `Ruta 04 EGZ-962` y `Ruta 05 EGX-924`):

### A. Visor Web Interactivo en Vivo de Sectores (Recomendado para explorar calle por calle)
* **Script:** [visor_live_sectores.py](../src/visor_live_sectores.py)
* **Fuente que carga:** [grafo_chachapoyas_sectorizado.graphml](../data/grafo_chachapoyas_sectorizado.graphml) + metadatos oficiales desde [sectores.json](../data/sectores.json).
* **Cómo abrirlo:**
  ```bash
  cd /home/abelwatt/Projects/garbage_proj
  uv run python src/visor_live_sectores.py
  ```
  Abre `http://localhost:8000` en el navegador. Permite **encender/apagar cada una de las 5 rutas oficiales** desde la leyenda inferior, ver conteo de nodos y kilómetros por ruta, y hacer clic en cualquier nodo o calle para ver su `edge_id`, longitud, sentido y sector asignado.

### B. Figuras Estáticas de Alta Resolución (Superposición exacta sobre el PNG oficial)
Ya están generadas y listas para abrir:
1. **En español (220 DPI):** [zonificacion_mapa_oficial.png](../outputs/zonificacion_mapa_oficial.png) — Panel (a): grafo proyectado en UTM Zona 18S directamente encima de [mapa-sectores de recoleccion.png](./mapa-sectores%20de%20recoleccion.png); Panel (b): red vial dirigida coloreada por las 5 rutas oficiales + acceso excluido al depósito.
2. **En inglés para el artículo (300 DPI):** [fig1_official_sectors.png](../outputs/fig1_official_sectors.png).
3. **Mejores rutas optimizadas por sector (ACO, 300 DPI):** [fig4_best_routes_map.png](../outputs/fig4_best_routes_map.png).

### C. Visor HTML Autónomo con Animación (`visor_rutas.html`)
* **Archivo listo para abrir directo en navegador:** [visor_rutas.html](../outputs/visor_rutas.html) (generado por [visor_rutas.py](../src/visor_rutas.py)).
* **Advertencia técnica:** Ya usa los colores y nombres oficiales (`Ruta 01 (EGP-360)` a `Ruta 05 (EGX-924)`), pero dibuja los **recorridos DCPP del pipeline antiguo** (que usa `Gu` no dirigido en tramos en vacío), no el grafo puro ni las rutas `Directed CARP` del artículo.

### D. Dashboard Municipal en Streamlit
* **Script:** [dashboard.py](../src/dashboard.py) (`cd /home/abelwatt/Projects/garbage_proj && uv run streamlit run src/dashboard.py` → `http://localhost:8501`).
* Muestra las 5 rutas oficiales (`Ruta 01` a `Ruta 05`), aunque alimentadas desde [rutas_chachapoyas.xlsx](../outputs/powerbi/rutas_chachapoyas.xlsx) con los 3 métodos antiguos (`Voraz`, `DCPP`, `CARP+Tabú`).

### E. Archivos Geoespaciales / Grafos para QGIS, Gephi o Python
* **Grafo con atributo `sector` en nodos y aristas:** [grafo_chachapoyas_sectorizado.graphml](../data/grafo_chachapoyas_sectorizado.graphml)
* **Diccionario maestro nodo→sector y arista→sector:** [sectores.json](../data/sectores.json)
* **Tabla de calles con geometría WKT (`LINESTRING`) y sector:** hoja `calles` dentro de [rutas_chachapoyas.xlsx](../outputs/powerbi/rutas_chachapoyas.xlsx) (importable directamente en **QGIS** como capa WKT en `EPSG:4326`).

> [!WARNING]
> **Bug activo al regenerar la sectorización o las figuras:** En [zonificacion_mapa_oficial.py](../src/zonificacion_mapa_oficial.py#L38) y [benchmark_metaheuristics.py](../src/benchmark_metaheuristics.py#L133) la ruta está escrita con errata como `"docs/mapa-secotes de recoleccion.png"`, mientras que el archivo real en disco se llama `"docs/mapa-sectores de recoleccion.png"`. Si ejecutas cualquiera de esos dos scripts hoy, fallará con `FileNotFoundError` hasta corregir esa cadena.

---

## 2. Auditoría del Planteamiento del Proyecto y Modelo de la Ciudad

### 2.1. Pérdida del 47 % de la Ruta 05 (`EGX-924`) durante la edición manual del grafo (**H-01 — CRÍTICO**)
El manuscrito (Sección 2.1) sostiene que el grafo original de OSM (`846 nodos`, `2,389 aristas`, `250.28 km` dirigidos / `132.09 km` de eje físico, descargado con `network_type="drive"`) fue depurado manualmente *"to remove unnavigable footpaths and narrow stairways"*, quedando en `256 nodos` y `646 aristas` (`120.00 km` dirigidos / `74.27 km` de eje físico).

Al medir la **cobertura bidireccional** entre los píxeles de las 5 rutas oficiales de [mapa-sectores de recoleccion.png](./mapa-sectores%20de%20recoleccion.png) y los grafos del proyecto (radio $\le 8\text{ px} \approx 50\text{ m}$):

| Ruta Oficial URS-MPCH | Píxeles en mapa oficial | Cobertura por OSM Original (`drive`) | Cobertura por Grafo Curado (`corregido`) | Diagnóstico |
|---|---:|---:|---:|---|
| **Ruta 01 (`EGP-360`)** | 3,499 px | 100.0 % | **99.3 %** | Completa |
| **Ruta 02 (`EGI-282`)** | 3,045 px | 100.0 % | **100.0 %** | Completa |
| **Ruta 03 (`EGZ-917`)** | 3,066 px | 100.0 % | **93.4 %** | Faltan conectores norte |
| **Ruta 04 (`EGZ-962`)** | 6,653 px | 96.9 % | **98.1 %** | Completa (incluye trazos añadidos) |
| **Ruta 05 (`EGX-924`)** | 2,346 px | **100.0 %** | **53.0 %** | **Falta el 47.0 % de la ruta (malla noreste eliminada)** |

![Superposición actual: observa en el cuadrante superior derecho del Panel (a) toda la cuadrícula azul de la Ruta 05 sin aristas del grafo curado](../outputs/fig1_official_sectors.png)

![Grafo OSM original (`network_type="drive"`): sí contiene íntegra la malla vial del noreste (Santo Toribio de Mogrovejo / San Carlos)](../outputs/mapa_city2graph_directo.png)

![Mapa oficial de sectores de recolección URS-MPCH](./mapa-sectores%20de%20recoleccion.png)
* **Impacto en las conclusiones del artículo:** El artículo reporta únicamente la métrica en un sentido (*precisión*: 93.6 % de las aristas del grafo curado caen a $\le 50\text{ m}$ del mapa oficial), ocultando la *exhaustividad (recall)*. Como resultado, la Ruta 05 aparece artificialmente pequeña (`14 nodos`, `27 arcos`, `12.77 km`, `6.14 h`) y la Sección 3.2 propone **reasignar carga de la Ruta 04 hacia la Ruta 05**, recomendación inválida si casi la mitad de las calles reales de la Ruta 05 fueron omitidas del grafo.

### 2.2. Artefactos de color HSV y "componentes desconexas" artificiales (**H-02 — CRÍTICO**)
En [zonificacion_mapa_oficial.py](../src/zonificacion_mapa_oficial.py#L139-L145), la clasificación automática por proximidad a máscaras HSV generó fragmentos espurios:
1. **Mezcla Rojo + Verde = Naranja en el centro histórico:** En la frontera entre la Ruta 01 (verde) y la Ruta 02 (roja), el mapa municipal traza ambas líneas adyacentes. El *antialiasing* RGB mezcla rojo y verde generando matices `H ∈ [22°, 65°]` (rango HSV de la Ruta 03). Esto asignó **3 arcos aislados de ~100 m** en pleno centro (`Av. Libertad` en dos cuadras junto a la Plaza de Armas y `Jr. Ayacucho`, componentes 5, 6 y 7 del Sector 2) a la **Ruta 03 (`EGZ-917`, zona norte)**, obligando al camión del norte a bajar hasta el centro histórico solo por tres cuadras aisladas.
2. **Polígono azul al norte del centro:** Justo encima de la malla roja (`lon ≈ -77.867, lat ≈ -6.224`) existe un rectángulo azul cerrado en el mapa base (infraestructura/reservorio) y pequeños trazos oscuros periféricos que fragmentaron la Ruta 03 (`comp 4`) y asignaron 4 micro-bolsones desconexos a la Ruta 05 (`comps 2–5`).
3. **Consecuencia:** La Tabla 1 (`Connected Components: 1, 1, 7, 5, 5`) y la Discusión atribuyen esa fragmentación a "ineficiencias municipales reales", cuando varias de esas micro-componentes son **errores de vectorización por raster HSV** y por eliminación de calles conectoras en el grafo curado.

### 2.3. Doble conteo de calles bidireccionales: *Directed CARP* vs. *Mixed CARP* (**H-08a — MAYOR**)
La inspección topológica exacta de [grafo_chachapoyas_corregido.graphml](../data/grafo_chachapoyas_corregido.graphml) muestra:
* **184 tramos físicamente unidireccionales** (solo existe $u \to v$): **`28.54 km`**.
* **231 tramos físicamente bidireccionales** (existen $u \to v$ y $v \to u$, es decir, **462 arcos dirigidos**): **`45.73 km`** de eje vial físico, pero **`91.45 km`** al sumar ambos arcos opuestos.
* **Longitud física total de calles del grafo curado:** **`74.27 km`** (de los cuales ~`65.5 km` son calles servidas tras excluir accesos al depósito), frente a los **`111.27 km`** de arcos requeridos.

En jirones y calles residenciales angostas de Chachapoyas (calzada única de 6–9 m sin berma central), la recolección domiciliaria atiende **ambas aceras en una sola pasada**. Forzar ambos arcos $(u,v)$ y $(v,u)$ como requeridos en $R_s$ duplica artificialmente el servicio en todas las vías bidireccionales. En Investigación de Operaciones, una red con calles unidireccionales (arcos) y calles bidireccionales servidas en una sola pasada (aristas) se modela como un **Mixed Capacitated Arc Routing Problem (MCARP)** (o si se adopta *Directed CARP* asumiendo recolección por acera separada, dicha hipótesis operativa debe justificarse explícitamente y ajustarse la densidad lineal de residuos a la mitad por sentido).

### 2.4. Inconsistencia entre el atributo `oneway` y la topología real, y aristas excluidas
1. **Atributo `oneway` corrupto en el GraphML:** El manuscrito (Sección 2.1, párrafo `[016]`) afirma que el grafo contiene *"245 one-way arcs and 401 bidirectional street segments"*. Esos números provienen de contar el atributo crudo `oneway="true"` (245) y `oneway="false"` (401), que quedó desincronizado tras usar el editor web: **42 arcos topológicamente unidireccionales tienen `oneway="false"`**, y **103 pares bidireccionales tienen `oneway="true"`**. Además, 401 es un conteo de *arcos dirigidos*, no de *street segments*.
2. **Contradicción aritmética en aristas excluidas (`646 - 3 ≠ 640`):**
   * El párrafo `[016]` dice: *"Four access nodes and **three** external road segments ... (totaling 8.73 km) are excluded ... leaving 640 required directed street arcs"* ($646 - 3 = 643 \neq 640$).
   * La nota al pie de la Tabla 1 (`[021]`) dice **"six access/depot-boundary arcs (8.73 km)"** ($646 - 6 = 640$).
   * En [zonificacion_mapa_oficial.py](../src/zonificacion_mapa_oficial.py#L201), la condición `if u in EXCLUDED_NODES or eid in EXCLUDED_EDGES` excluyó los 3 arcos de `EXCLUDED_EDGES` (`8.45 km`) **más 3 arcos urbanos salientes** desde los nodos frontera `5430646999` y `635223275` (`232.5 m`, `23.1 m` y `24.4 m` en Jr. Higos Urco), dejando sus arcos recíprocos entrantes como *requeridos* (asimetría involuntaria).
3. **Ubicación y denominación del "Municipal Depot":** El nodo `af3202cd...` (`-77.8393, -6.2196`, al este hacia la ruta Huancas/botadero) debe identificarse con precisión indicando si corresponde a la **infraestructura de disposición final (botadero controlado / relleno sanitario municipal)** o a la **cochera/maestranza municipal**, ya que en un ciclo con 2 viajes (`Q_serv = 20 km`), el viaje intermedio descarga en el **sitio de disposición final**, mientras que la salida matutina y el cierre del turno ocurren en la **cochera municipal** (si no coinciden espacialmente, debe aclararse).

---

## 3. Auditoría de los Métodos de Solución y Diseño Experimental

### 3.1. `DCPP-LB` / `DCPP-MST` NO es una cota inferior en sectores desconexos (**H-05 — CRÍTICO**)
En [metaheuristics_carp.py](../src/metaheuristics_carp.py#L518-L632) y [benchmark_metaheuristics.py](../src/benchmark_metaheuristics.py#L496), `solve_dcpp_directed` se etiqueta como `DCPP-Dirigido (LB)` y se calcula `gap_vs_dcpp_lb_pct`.
* Cuando $R_s$ tiene múltiples componentes conexas (Rutas 03, 04 y 05), hallar el circuito mínimo sin capacidad es el **Directed Rural Postman Problem (DRPP)**, que es **NP-hard**.
* `solve_dcpp_directed` balancea grados *antes* de conectar componentes, agrega puentes bidireccionales avaros `(bu, bv) + (bv, bu)` y finalmente añade una ida y vuelta separada `depot → circuit_start → ... → circuit_start → depot` eligiendo `circuit_start` solo por `d(depot, n)` en lugar de `d(depot, n) + d(n, depot)` o integrando el depósito al circuito.
* **Prueba numérica irrefutable en [benchmark_metaheuristics.json](../outputs/benchmark_metaheuristics.json#L777-L815):**
  * En **Sector 4 (Ruta 05)**: `dcpp_lb = 32.17 km`, mientras que **las 5 metaheurísticas con capacidad hallan rutas factibles de `30.71 km`** (`30.71 km < 32.17 km`, ¡`1.46 km` menos que la supuesta cota inferior!).
  * Incluso en sectores conexos (Rutas 01 y 02), no integrar el depósito dentro del grafo requerido (o no minimizar $d(v_0, n) + d(n, v_0) - \text{atajo}$) hace que `depot → start → start → depot` tampoco sea una cota inferior válida del tour con depósito cuando $v_0 \notin V(R_s)$.
* **Cómo corregirlo:** Para obtener una **verdadera cota inferior matemática** de *Directed CARP* en cada sector $s$ con $K_{\min} = \lceil L(R_s)/Q_{\text{serv}} \rceil$ viajes, o bien:
  1. Resolver exactamente el flujo entero mínimo de balanceo + conectividad (MILP de relajación de 1 vehículo / $K_{\min}$ retornos al depósito con `scipy.optimize.milp` o `pulp`, que para 256 nodos tarda $< 0.2\text{ s}$ y da la **cota inferior exacta garantizada**), o bien
  2. Renombrar `DCPP-MST` en código, JSON, figuras y tablas estrictamente como *"Uncapacitated Eulerian-bridging heuristic (DRPP-MST)"* y eliminar cualquier referencia a *"lower bound (LB)"*.

### 3.2. Colapso de los operadores continuos en `HFPSO` y `POA` (**H-03 — CRÍTICO**)
La auditoría experimental sobre [metaheuristics_carp.py](../src/metaheuristics_carp.py#L889-L1104) demostró por qué las curvas de `HFPSO` y `POA` en la Figura 4 muestran escalones cada 2 iteraciones y se aplanan por completo desde la iteración 8:

![Curvas de convergencia actuales: obsérvese el inicio en ~502 km (ciudad) de HFPSO y POA, los escalones exactos cada 2 iteraciones (cuando actúa fast_local_search) y la línea plana horizontal desde la iteración 8 hasta la 40](../outputs/fig3_convergence_curves.png)

1. **Destrucción de la solución inicial voraz:** `_perm_to_keys` asigna claves equiespaciadas $0, \frac{1}{m-1}, \frac{2}{m-1}, \dots, 1$. Para $m = 177$ (Ruta 02), arcos consecutivos distan $\Delta k = 0.00568$. En las líneas 906 y 1032 se suma ruido gaussiano $\sigma = 0.03 \approx 5.3\,\Delta k$, desplazando cada arco $\pm 10$ posiciones y rompiendo todas las cadenas viales contiguas: un tour voraz de **`38.89 km`** pasa instantáneamente a **`92.04 km`** (`~502 km` a nivel ciudad en iteración 0).
2. **Operadores continuos inoperantes (`0/20` mejoras):** En `HFPSO` y `POA`, los saltos vectoriales (`alpha_ff = 0.22`, velocidades `[-0.35, 0.35]`, `prey - 2*pop[i]`) alteran las claves en órdenes de magnitud mayores que $\Delta k$, equivaliendo a barajar aleatoriamente la permutación. Al medir en Ruta 02 (`seed=1`):
   * Iteraciones impares (solo operador de enjambre `HFPSO` o `POA`): **0 mejoras en 20 intentos (`0/20`)**.
   * Iteraciones pares (`fast_local_search` con `max_sweeps=1`): **100 % de las mejoras**, hasta que `max_sweeps=1` alcanza un óptimo local simple en la iteración 8–12 y queda estancado.
   * Por eso `HFPSO` y `POA` empatan estadísticamente (`p_Holm = 0.4645`) y **pierden en promedio contra el simple `Greedy-Split` en la Ruta 02** (`36.07 km` y `35.88 km` vs. `35.69 km` de `Greedy-Split`, Tabla 4).
3. **Cómo corregirlo:**
   * Reducir la perturbación inicial de claves a $\sigma \approx \frac{0.5}{m}$ (preservando vecindad local) e incluir al menos 1 partícula voraz sin ruido o con ruido mínimo.
   * Usar operadores discretos de posición/velocidad para permutaciones (secuencias de *swaps/insertions*, *path relinking* hacia `pbest`/`gbest`, o cruce basado en posición como en PSO/FA discreto para VRP/CARP) en lugar de suma euclidiana cruda sobre rangos SPV.

### 3.3. Tergiversación involuntaria de la codificación `SR-1` de Pham & Van Tran [10] (**H-04 — CRÍTICO**)
* Al verificar el PDF original de Pham & Van Tran (2024) [10] (p. 2951–2952), **SR-1** (introducida por Ai & Kachitvichyanukul, 2009) es una representación continua de **$(n + 2m)$ dimensiones** para CVRP donde las últimas $2m$ coordenadas representan puntos cartesianos $(x_v, y_v)$ de cada vehículo para agrupar clientes antes de secuenciarlos.
* En [metaheuristics_carp.py](../src/metaheuristics_carp.py#L1061), `solve_poa` **no implementa SR-1**; usa un vector de dimensión $m$ decodificado con `_keys_to_perm` (`np.argsort`, idéntico al SPV de `solve_hfpso`) seguido de *Prins Split*.
* **Acción requerida:** O bien implementar genuinamente SR-1 adaptada a puntos medios de arcos requeridos, o bien describir con total honestidad en el texto y en la Tabla 2 que tanto `HFPSO` como `POA` se adaptaron a *Directed CARP* mediante **codificación Random-Key (SPV) + decodificación exacta Prins Split + búsqueda local discreta** (citando a Bean, 1994 para Random Keys y eliminando la frase errónea *"elite SR-1 local polish"*).

### 3.4. Asimetría en el presupuesto computacional y búsqueda local (`fast_local_search`)
1. **Presupuesto desigual entre algoritmos:**
   * Evaluaciones de `split_cost` por corrida: `VNS-SA` $\le 321$, `ACO` $= 481$, `GA` $= 904$, `HFPSO` $= 984$, `POA` $= 1{,}944$.
   * Barridos de `fast_local_search` por corrida: `VNS-SA` ejecuta hasta **320 barridos** (1 tras cada *shake*, consumiendo `24.94 s`), `ACO` y `GA` ~**75–80 barridos**, mientras `HFPSO` y `POA` solo ejecutan **40 barridos** de `max_sweeps=1`. Para una comparación justa en *Operations Research*, conviene fijar un **presupuesto común** (mismo número máximo de evaluaciones de función objetivo o mismo tiempo límite de CPU por sector) o reportar explícitamente el compromiso calidad–presupuesto y realizar la calibración de hiperparámetros (la Tabla 2 dice *"calibrated parameters"* y [Metricas-Modelos_Metodos.txt](./Metricas-Modelos_Metodos.txt#L72) menciona Diseño de Taguchi, pero no existe ningún experimento Taguchi en el repositorio).
2. **`fast_local_search` optimiza el *giant tour* sin evaluar fronteras de viaje *Split*:** En [metaheuristics_carp.py](../src/metaheuristics_carp.py#L315-L470), los deltas $\Delta$ de *Relocate*, *Or-opt-2* y *Swap* evalúan únicamente transiciones consecutivas `dh[prev][next]` del tour gigante, ignorando que en sectores de $\ge 2$ viajes (Rutas 01, 03 y 04) existe un corte donde el camión va y vuelve al depósito (`to_d[a] + d_to[b]` en vez de `dh[a][b]`). Aunque en 150 pruebas aleatorias no empeoró `split_cost`, pierde mejoras inter-viaje cercanas al punto de corte del depósito.

### 3.5. Divergencia interna del repositorio (Dos pipelines incompatibles) (**H-10b — MAYOR**)
```mermaid
flowchart TD
    G["grafo_chachapoyas_corregido.graphml + sectores.json"] --> P1["Pipeline Antiguo (Gu NO dirigido - viola sentidos)"]
    G --> P2["Pipeline Manuscrito (G_nav dirigido - respeta sentidos)"]
    P1 --> M1["main.py / voraz.py / dcpp.py / carp_tabu.py"]
    M1 --> V1["visor_rutas.html + exportar_powerbi.py + dashboard.py"]
    P2 --> M2["metaheuristics_carp.py + benchmark_metaheuristics.py"]
    M2 --> V2["benchmark_metaheuristics.json + fig1..fig4 + manuscrito .docx"]
```
* `main.py`, `dcpp.py`, `voraz.py`, `carp_tabu.py`, `visor_rutas.py`, `exportar_powerbi.py` y `dashboard.py` calculan caminos en vacío sobre **`Gu` (no dirigido)**, haciendo que el camión circule en contra del tránsito en calles de un solo sentido.
* En [carp_tabu.py](../src/carp_tabu.py#L85), el operador `2-opt` invierte el orden de una sublista de arcos dirigidos sin invertir los arcos, y `_build_route` limita a `30 km` la distancia *total* (incluyendo ida y vuelta al depósito), disparando la Ruta 04 a **`105.67 km`** (`291.18 km` total ciudad, mucho peor que `Voraz = 216.85 km`).
* [README.md](../README.md) y [CLAUDE.md](../CLAUDE.md) aún reportan las cifras antiguas con K-Means (`DCPP 169.82 km`, `CARP+Tabú 209.75 km`, Python 3.10).

---

## 4. Auditoría de Métricas Operativas, Económicas y Ambientales

Contrastando los parámetros de [metaheuristics_carp.py](../src/metaheuristics_carp.py#L33-L44) contra el artículo publicado por la propia autora del mapa base (**Sopla Mas, 2022 [7]**, *Rev. Cient. Pakamuros*, Vol. 10, N.° 4, pp. 1–9, Tabla 1 y p. 3):

1. **Sobrestimación casi 3× de la masa de residuos de Chachapoyas (`50.07 t/día` vs. `17.5 t/día` reales):**
   * Sopla Mas [7] (p. 3) reporta oficialmente para Chachapoyas (`32,589` hab.): **`17.5 t/día` de generación diaria de RSU** ($\approx 0.537\text{ kg/hab/día}$).
   * El modelo asume una densidad lineal uniforme de `0.45 t/km` sobre `111.27 km` de arcos dirigidos, lo que equivale a **`50.07 t por ciclo completo`** (`300.4 t/semana` a 6 ciclos/semana), casi **3 veces la generación real de toda la ciudad**.
   * Con `17.5 t/día` repartidas en la red actual (`111.27 km` dirigidos $\Rightarrow 0.157\text{ t/km}$; o si se restaura la Ruta 05 completa, ~`130 km` dirigidos $\Rightarrow 0.135\text{ t/km}$), un compactador de **8–9 t** (capacidad típica de ~`15 m³` compactados) **no se llena a los `20.0 km` de arcos dirigidos**, salvo en días pico (p. ej., lunes tras suspensión dominical). Ajustar `Q_serv` a la generación real de `17.5 t/día` cambiará el número de viajes requeridos por ruta y la factibilidad del turno de 8 h.
2. **Frecuencias semanales, horarios y tipo de recolección reales por ruta (Tabla 1 de Sopla Mas [7]):**
   * **Rutas 01 (`EGP-360`) y 02 (`EGI-282`):** Recolección **convencional**, lunes a sábado (**6 días/semana**), `5:00 a.m. – 1:00 p.m.` (8 h).
   * **Rutas 03 (`EGZ-917`) y 04 (`EGZ-962`):** Recolección **selectiva** (orgánicos lunes/miércoles/jueves/viernes; inorgánicos martes/sábado, según [tesis_utrm.pdf](./garbage-references/tesis_utrm.pdf) p. 28), lunes a sábado (**6 días/semana**), `6:00 a.m. – 2:00 p.m.` (8 h).
   * **Ruta 05 (`EGX-924`):** Recolección **convencional**, **martes, jueves y sábado (3 días/semana = 156 ciclos/año, NO 312)**, en turno partido `8:00 a.m. – 12:00 p.m.` y `2:00 p.m. – 6:00 p.m.`.
   * Multiplicar las 5 rutas uniformemente por `312 ciclos/año` sobrestima al doble el kilometraje, diésel, soles y $\text{CO}_2$ anuales de la Ruta 05.
3. **Velocidad única de `5.0 km/h` tanto en servicio como en traslado en vacío (*deadheading*):**
   * En [metaheuristics_carp.py](../src/metaheuristics_carp.py#L480), `time_h = dist_km / 5.0` aplica `5.0 km/h` tanto a los `111.27 km` de recolección activa como a los `114.21 km` de recorrido en vacío y traslados al depósito (8.4 km por viaje por carretera/acceso).
   * Un camión compactador recolecta a `4–6 km/h`, pero transita en vacío y hacia el depósito a **`20–35 km/h`** (además de ~`20–30 min` de descarga por viaje). Usar `5.0 km/h` para los `114 km` en vacío infla severamente las horas operativas reportadas (`45.10 h` totales y `12.87 h` en Ruta 04): separando $t = \frac{d_{\text{serv}}}{v_{\text{serv}}} + \frac{d_{\text{dh}}}{v_{\text{dh}}} + n_{\text{viajes}} \cdot t_{\text{descarga}}$ (p. ej., $v_{\text{serv}} = 5\text{ km/h}$, $v_{\text{dh}} = 22\text{ km/h}$, $t_{\text{descarga}} = 0.4\text{ h}$), la Ruta 04 toma $\frac{37.51}{5} + \frac{26.85}{22} + 2(0.4) = \mathbf{9.52\text{ h}}$ (sigue superando el turno de 8 h, pero es un valor ingenierilmente mucho más realista y defendible ante revisores).
4. **Protocolo estadístico:**
   * Emparejar la semilla `k` entre algoritmos distintos en Friedman y Wilcoxon de rangos con signo sobre **una sola instancia urbana** asume bloques pareados donde la semilla `k` no comparte solución inicial común entre GA, ACO, HFPSO, VNS-SA y POA. Dado que también calculas Kruskal–Wallis ($H = 130.42$), conviene complementar o respaldar los contrastes *post-hoc* con **Mann–Whitney U (no pareado) + corrección de Holm** (o inicializar cada semilla `k` desde el mismo conjunto base de permutaciones iniciales para justificar estrictamente el diseño por bloques pareados).

---

## 5. Auditoría Minuciosa del Manuscrito (`manuscrito_chachapoyas_sustainability.docx`)

### 5.1. Formato Editorial MDPI *Sustainability* y Tipografía Word
1. **Orden de citas violado (**H-06 — CRÍTICO**):**
   * Orden actual de primera aparición en el texto: `[1]` → `[2]` → `[3]` → **`[9]`** → **`[10]`** → **`[11]`** → **`[12]`** → `[4]` → `[5]` → **`[13]`** → **`[14]`** → `[6]` → `[7]` → `[8]` → `[15]`.
   * *Regla MDPI:* Las referencias deben numerarse estrictamente `[1], [2], [3]...` según su primera aparición en el manuscrito.
2. **Ecuaciones y notación matemática en ASCII/LaTeX crudo (**H-07 — CRÍTICO**):**
   * La Ecuación (1) (`V_0 = 0, V_j = min_{0 ≤ i < j, Σ_{t=i+1}^{j} l(a_t) ≤ Q_serv} [...]`), las variables en prosa (`G_nav`, `Q_serv`, `R_s`, `m_s`, `v_0`, `a_{m_s}`, `V_{m_s}`, `p_c`, `p_m`, `η_{ij}`, `τ_min`, `[0, 1]^m`, `β_0`, `c_1`, `T_0`, `k_max`, `p_Holm`) y la fórmula química `CO2` aparecen con guiones bajos `_`, llaves `{}` y acentos circunflejos `^` literales.
   * En Word para MDPI, `CO2` debe llevar subíndice real ($\text{CO}_2$), las variables en línea deben usar cursiva + `<w:vertAlign w:val="subscript"/>` / `"superscript"`, y la Ecuación (1) debe construirse con **Office Math Markup Language (OMML, `<m:oMathPara>`)**.
3. **Placeholder editorial sin borrar en `Author Contributions` (párrafo `[070]`):**
   * Contiene textualmente: `[Authors to verify and finalize individual CRediT roles prior to submission.]`. Debe eliminarse y diferenciarse o confirmarse la asignación real de roles CRediT de A.R.L.L. y E.N.C.Z.
4. **Volumen incorrecto en encabezado y pie de página (`header1.xml` y `footer1.xml`):**
   * Dice `Sustainability 2026, 17, x FOR PEER REVIEW`. *Sustainability* inició en 2009 (Vol. 1 = 2009, Vol. 17 = 2025, **Vol. 18 = 2026**). Debe decir `Sustainability 2026, 18, x`.
5. **Imágenes huérfanas de plantilla dentro del `.docx`:**
   * El archivo ZIP conserva `word/media/image3.png` y `word/media/image4.png` (`rId15`, `rId16`) no referenciadas en `document.xml`. Conviene limpiarlas en [generar_manuscrito_mdpi.py](../src/generar_manuscrito_mdpi.py#L386).
6. **Extensión del Abstract:** 197 palabras (cumple el límite MDPI $\le 200$ palabras).

### 5.2. Inconsistencias Internas de Redacción, Cifras y Referencias Cruzadas
* **Sección 2.1 (`[016]` vs. `[021]`):** `"three external road segments ... leaving 640"` ($646 - 3 \neq 640$) contradice la nota de la Tabla 1 (`"six access/depot-boundary arcs"`).
* **Sección 3.2 (`[052]`):**
  1. Cita `(Table 4 and Figure 4)` al hablar de la estructura espacial de rutas por sector, pero el mapa de rutas óptimas es **Figure 3** (`Figure 4` son las curvas de convergencia).
  2. Afirma que las Rutas 02 y 05 *"consistently complete within 6.2–6.8 h"*, pero con ACO la Ruta 05 tarda **`6.14 h`** (menor que `6.2 h`) y con HFPSO/POA la Ruta 02 tarda **`7.21 h` / `7.18 h`** (mayor que `6.8 h`). Esos rangos (`6.2–6.8 h` y `9.1–10.2 h` para Rutas 01 y 03, donde en realidad ACO da `9.92 h` y `9.59 h` y POA llega a `10.86 h`) quedaron fijados manualmente de una corrida previa en [generar_manuscrito_mdpi.py](../src/generar_manuscrito_mdpi.py#L687-L688).
* **Tabla 1 (`Nodes = 252*`):** La suma `66 + 71 + 45 + 56 + 14 = 252` corresponde a la partición disjunta de nodos por voto mayoritario, mientras que las subredes de arcos por sector abarcan `80, 93, 58, 67 y 19` nodos (porque los nodos de frontera pertenecen a más de una ruta). Conviene aclararlo en una nota breve para evitar que un lector confunda `14 nodos / 27 arcos` con el grado interno real.
* **Tabla de Abreviaturas (`[079]`):** Usa en el texto `SR-1`, `OX`, `RCL`, `IPCC`, `DEM`, `PEN`, `MPCH` y `UNTRM` sin incluirlas en la tabla final de abreviaturas (o viceversa, `CVRP` solo se menciona una vez).
* **Data Availability Statement (`[074]`):** Menciona *"archived in the project repository and available from the corresponding author upon reasonable request"*. MDPI *Sustainability* alienta fuertemente depositar el grafo y código en un repositorio público con DOI (Zenodo / GitHub release) antes de la aceptación.

---

## 6. Auditoría Completa de Citas y Referencias Bibliográficas

### 6.1. Verificación Individual de las 15 Referencias Actuales (CrossRef / OpenAlex / PDFs Primarios)

| N.° | Referencia en el manuscrito | Estado DOI / CrossRef | Exactitud de metadatos y formato MDPI | Fidelidad Cita–Afirmación en el texto |
|---:|---|---|---|---|
| **[1]** | De-la-Mata-Moratilla et al., *Sci. Rep.* **2026**, *16*, 6903. | **Válido** (`10.1038/s41598-026-38110-9`) | Metadatos exactos. | **Cita secundaria impropia:** Se cita para la cifra global `>2 Gt/año → 3.4 Gt en 2050`, pero [1] toma ese dato del Banco Mundial (**Kaza et al., 2018**, *What a Waste 2.0*). Debe citarse la fuente primaria Kaza et al. (2018) (sola o junto con [1]). |
| **[2]** | Benitez-Bravo et al., *J. Air Waste Manag. Assoc.* **2021**, *71*, 1415–1427. | **Válido** (`10.1080/10962247.2021.1957040`) | Metadatos exactos. | **Parcialmente mal atribuida:** Sí respalda `0.62 L/km` y ahorros del `9%–20%` en distancia/GEI en contexto latinoamericano. **NO contiene** la cifra `60%–85%` del presupuesto municipal ni menciona un camión compactador de **`9-tonne payload`**. |
| **[3]** | Thakur et al., *Sci. Rep.* **2024**, *14*, 14853. | **Válido** (`10.1038/s41598-024-64133-1`) | Metadatos exactos. | Correcta para revisión de metaheurísticas + SIG en ruteo de residuos. |
| **[4]** | Luo et al., *Appl. Math. Model.* **2024**, *126*, 753–771. | **Válido** (`10.1016/j.apm.2023.11.009`) | Metadatos exactos. | **Verificada al 100 %:** Respalda umbral `0.8`, reducción de costos `40%–60%` y reducción de flota ~`50%` sin desbordes. |
| **[5]** | Miftahadi et al., *J. Mater. Cycles Waste Manag.* **2024**, *26*, 1569–1587. | **Válido** (`10.1007/s10163-024-01910-0`) | Metadatos exactos. | **Parcialmente mal atribuida:** Sí respalda el escenario nocturno inspirado en Fukuoka, ahorro de `46%` y aumento de productividad `+200%` (triplicar). **NO menciona en ninguna parte el factor `2.68 kg CO2/L`** (eliminar `[5]` de la cita del factor de emisión en Sección 2.4). |
| **[6]** | Singh et al., *Environ. Dev. Sustain.* **2025**. | **Válido** (`10.1007/s10668-025-05975-1`) | Artículo *Online First* sin volumen/páginas asignados aún en CrossRef/OpenAlex. Formato aceptable; verificar si recibe volumen al momento del envío. | Correcta para brecha de sistemas inteligentes de gestión de RSU. |
| **[7]** | Sopla Mas, *Rev. Cient. Pakamuros* **2022**, *10*(4). | **Válido** (`10.37787/m4f63d45` → OJS UNJ art. 196) | **Incompleta en formato MDPI:** Faltan las páginas **`1–9`** y sobra el número `(4)` sin páginas. Formato MDPI correcto: *Rev. Cient. Pakamuros* **2022**, *10*, 1–9. | Fuente clave de las 5 rutas URS-MPCH; el manuscrito debe incorporar sus datos reales (`17.5 t/día`, frecuencias y recolección selectiva vs. convencional). |
| **[8]** | Sopla Mas, Tesis de Maestría, UNTRM, **2022**. | **Verificada** ([tesis_utrm.pdf](./garbage-references/tesis_utrm.pdf)) | Correcta. Opcional: añadir URL del repositorio institucional UNTRM si está disponible públicamente. | Correcta (Figura 4 mapa base, `32,589` hab., `1,977` reportes Survey123 en Santo Toribio, El Prado y Las Lomas). |
| **[9]** | Hess et al., *Cent. Eur. J. Oper. Res.* **2024**, *32*, 399–434. | **Válido** (`10.1007/s10100-023-00892-y`) | Metadatos exactos. | Excelente *survey* reciente sobre ruteo de recolección de residuos (VRP vs. ARP). |
| **[10]** | Pham, V.H.S.; Van Tran, T., *Asian J. Civ. Eng.* **2024**, *25*, 2947–2962. | **Válido** (`10.1007/s42107-023-00955-0`) | **Error en apellido del 2.° autor:** En CrossRef el apellido es `Tran` y el nombre `Thiet Van` → debe escribirse **`Tran, T.V.`** (y en prosa *Pham and Tran [10]*). | Cita pertinente, pero debe corregirse la descripción de `SR-1` (ver **H-04**). |
| **[11]** | Kaya, S., *Neural Comput. Appl.* **2023**, *35*, 7107–7124. | **Válido** (`10.1007/s00521-022-08173-6`) | Metadatos exactos. | Respalda el `31%` de mejora en Şanlıurfa con HFPSO + búsqueda local (revisar codificación discreta, ver **H-03**). |
| **[12]** | Wang et al., *IEEE Trans. Veh. Technol.* **2025**, *74*, 2129–2142. | **Válido** (`10.1109/TVT.2024.3417976`) | Metadatos exactos (7 autores verificados). | Respalda ACO mejorado en transporte de RSU, aunque [12] no es la fuente primaria de **MMAS** (citado en Sección 2.3 tras MMAS; para MMAS debe citarse a Stützle & Hoos, 2000). |
| **[13]** | Lu et al., *Environ. Sci. Pollut. Res.* **2023**, *30*, 35076–35095. | **Válido** (`10.1007/s11356-022-24547-8`) | Exacto (publicado online dic. 2022, volumen impreso 30 de 2023). | Respalda optimización baja en carbono en recolección clasificada. |
| **[14]** | González et al., *Ann. Oper. Res.* **2025**, *350*, 979–1015. | **Válido** (`10.1007/s10479-025-06626-4`) | Metadatos exactos. | Correcta para PVRP-CFL en recolección de residuos. |
| **[15]** | IPCC, *2006 IPCC Guidelines*, Vol. 2, Ch. 3, **2006**. | Fuente institucional oficial | Correcta, pero **ojo técnico**: la Tabla 3.2.1 del IPCC da `74,100 kg CO2/TJ` (base energética); el valor volumétrico `2.68 kg CO2/L` proviene de combinar ese factor IPCC con el poder calorífico/densidad del diésel (estándar US EPA / GHG Protocol). Conviene precisarlo en media línea. | Respalda el factor de combustión móvil diésel con esa aclaración volumétrica. |

### 6.2. Referencias Seminales Faltantes (Imprescindibles para *Sustainability*)
Un artículo de investigación original en *Sustainability* suele requerir **30–45 referencias**. Actualmente faltan las fuentes primarias de los modelos y algoritmos que constituyen el núcleo matemático del artículo:
1. **Lacomme, P.; Prins, C.; Ramdane-Chérif, W. (2004)** — *Competitive Memetic Algorithms for Arc Routing Problems*, *Ann. Oper. Res.* **2004**, *131*, 159–185 (y/o **Prins, C., 2004**, *Comput. Oper. Res.* **2004**, *31*, 1985–2002): **obligatoria**, ya que el método *Prins Split* se menciona 11 veces y define la Ecuación (1) sin cita.
2. **Golden, B.L.; Wong, R.T. (1981)** — *Capacitated Arc Routing Problems*, *Networks* **1981**, *11*, 305–315: formulación original y prueba NP-hard del CARP.
3. **Kaza, S.; Yao, L.; Bhada-Tata, P.; Van Woerden, F. (2018)** — *What a Waste 2.0: A Global Snapshot of Solid Waste Management to 2050*, World Bank: fuente primaria de `2.01 Gt → 3.40 Gt` en 2050 y del peso financiero de la recolección en municipios de ingresos medios/bajos.
4. **Ghiani, G.; Laganà, D.; Manni, E.; Musmanno, R.; Vigo, D. (2014)** (o **Sulemana et al., 2018**): fuente primaria clásica para el rango `60%–85%` del costo de recolección y transporte en gestión de RSU.
5. **Stützle, T.; Hoos, H.H. (2000)** — *MAX–MIN Ant System*, *Future Gener. Comput. Syst.* **2000**, *16*, 889–914: fuente primaria del algoritmo **MMAS** implementado en `solve_aco`.
6. **Mladenović, N.; Hansen, P. (1997)** (*Comput. Oper. Res.* **1997**, *24*, 1097–1100) y **Kirkpatrick, S.; Gelatt, C.D.; Vecchi, M.P. (1983)** (*Science* **1983**, *220*, 671–680): fuentes primarias de **VNS** y **Simulated Annealing**.
7. **Trojovský, P.; Dehghani, M. (2022)** — *Pelican Optimization Algorithm: A Novel Nature-Inspired Algorithm for Engineering Applications*, *Sensors* **2022**, *22*, 855: fuente original de **POA**.
8. **Bean, J.C. (1994)** (*ORSA J. Comput.* **1994**, *6*, 154–160) — *Genetic Algorithms and Random Keys for Sequencing and Optimization* (o **Ai & Kachitvichyanukul, 2009** si se implementa SR-1 real).
9. **Edmonds, J.; Johnson, E.L. (1973)** (*Math. Program.* **1973**, *5*, 88–124) y **Eiselt, H.A.; Gendreau, M.; Laporte, G. (1995)** (*Oper. Res.* **1995**, *43*, 399–414): fuentes primarias de DCPP y del Rural Postman Problem (DRPP).
10. **Derrac, J.; García, S.; Molina, D.; Herrera, F. (2011)** (*Swarm Evol. Comput.* **2011**, *1*, 3–18): referencia estándar para validación no paramétrica de metaheurísticas con Friedman + Wilcoxon + Holm.
11. Además, en [docs/garbage-references/](./garbage-references/) ya dispones de **18 PDFs adicionales relevantes** (p. ej. Abdallah et al. 2020, Rutqvist et al. 2020, *An IoT-Based Urban Waste Monitoring Platform...*, *Sustainable waste collection optimization using electric vehicles*, etc.) que pueden enriquecer el marco teórico hasta ~30–35 referencias sólidas.

---

## 7. Hoja de Ruta Recomendada de Corrección (Orden de Ejecución)

1. **Restaurar y limpiar el grafo vial + sectorización oficial:**
   * Recuperar desde [grafo_chachapoyas_original.graphml](../data/grafo_chachapoyas_original.graphml) la malla vial transitable faltante del noreste (`Ruta 05 - EGX-924`) y conectores del norte (`Ruta 03 - EGZ-917`).
   * Sincronizar el atributo `oneway` con la topología real y revisar los 3 arcos urbanos excluidos por error junto a los nodos frontera del depósito.
   * Corregir en [zonificacion_mapa_oficial.py](../src/zonificacion_mapa_oficial.py) el typo `mapa-sectores de recoleccion.png`, filtrar el rectángulo azul no vial y eliminar por post-procesamiento topológico los 3 micro-arcos de 100 m en el centro histórico causados por mezcla RGB Rojo+Verde.
2. **Alinear el modelo físico y operativo con la realidad de la URS-MPCH (Sopla Mas [7]):**
   * Decidir entre **Mixed CARP** (1 pasada en calles angostas de doble sentido, 1 sentido obligatorio en calles *one-way*) o **Directed CARP** con justificación explícita y densidad lineal calibrada a las **`17.5 t/día`** reales de Chachapoyas.
   * Incorporar las frecuencias reales por ruta (312 ciclos/año en Rutas 01–04; **156 ciclos/año** en Ruta 05) y velocidades diferenciadas ($v_{\text{servicio}}$ vs. $v_{\text{vacío}}$ + tiempo de descarga).
3. **Corregir algoritmos y cota de referencia:**
   * Reparar la escala de ruido inicial y los operadores discretos/híbridos de `HFPSO` y `POA` (y alinear la descripción `Random-Key / SPV` vs. `SR-1`).
   * Sustituir `DCPP-LB` por una cota inferior MILP exacta o renombrarla rigurosamente como referencia heurística sin capacidad (`DRPP-MST`).
   * Unificar o actualizar los scripts antiguos (`main.py`, `visor_rutas.py`, `exportar_powerbi.py`, `dashboard.py`, `README.md`) para que no contradigan el modelo dirigido `G_nav`.
4. **Re-ejecutar el benchmark y regenerar el manuscrito `.docx`:**
   * Reordenar todas las referencias `[1]..[N]` por orden estricto de aparición, añadir las ~10–15 citas seminales faltantes (empezando por Prins/Lacomme 2004 y Kaza et al. 2018), corregir las 3 atribuciones erróneas y páginas de [7] / apellido de [10].
   * Renderizar ecuaciones y subíndices/superíndices en **OMML / formato nativo Word** (cero `_`, `^`, `{}` crudos), actualizar el encabezado a **Volumen 18 (2026)**, eliminar el placeholder de *Author Contributions* y limpiar imágenes huérfanas del `.docx`.
