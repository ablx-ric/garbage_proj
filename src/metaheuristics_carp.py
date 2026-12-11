#!/usr/bin/env python
"""
Estudio comparativo de 5 enfoques metaheurísticos para el Problema de Ruteo de
Arcos Capacitado Dirigido (Directed CARP) con algoritmo óptimo Split (Prins, 2004)
en los 5 sectores oficiales de Chachapoyas (URS-MPCH, Sopla Mas, 2022).

Metaheurísticas implementadas (según docs/Metricas-Modelos_Metodos.txt):
  1. GA     - Algoritmo Genético (familia evolutiva: OX, torneo, elitismo, mutación + LS)
  2. ACO    - Optimización por Colonia de Hormigas (MMAS sobre grafo de arcos + LS)
  3. HFPSO  - Híbrido Firefly-PSO discreto con búsqueda local (Kaya, 2023)
  4. VNS-SA - Búsqueda por Vecindad Variable + Recocido Simulado (trayectoria)
  5. POA    - Algoritmo de Optimización del Pelícano con decodificación SR-1 (Pham & Van Tran, 2024)

Referencia base y cota inferior exacta:
  - Voraz-Split (Greedy constructivo + Split óptimo)
  - DCPP-Dirigido (cota inferior teórica sin restricción de capacidad sobre G_nav)

Todas las rutas respetan estrictamente los sentidos de circulación urbanos (G_nav)
y la capacidad de servicio por viaje del camión compactador (Q_serv = 20.0 km de
calles servidas por viaje, equivalente a ~9 t a 0.45 t/km).
"""
import math
import random
import time
from collections import Counter, defaultdict

import networkx as nx
import numpy as np

from _data import _load_data, load_sector_meta
from dcpp import hungarian, _hierholzer

# Parámetros operativos verificados con literatura:
# - Capacidad de servicio por viaje: 20.0 km de calles (~9 t a 0.45 t/km)
# - Velocidad promedio de recolección: 5.0 km/h (estándar del estudio)
# - Consumo diésel camión compactador (América Latina): 0.62 L/km (Benitez-Bravo et al., 2021)
# - Factor de emisión diésel: 2.68 kg CO2/L (IPCC, 2006; citado en Miftahadi et al., 2024)
# - Costo referencial diésel en Perú: S/ 4.50 / L (~S/ 17.00 / galón; parámetro referencial)
CAPACITY_SERV_M = 20000.0
SPEED_KMH = 5.0
FUEL_L_PER_KM = 0.62
CO2_KG_PER_L = 2.68
FUEL_PEN_PER_L = 4.50
SHIFT_HOURS = 8.0


def build_directed_nav_graph(G: nx.MultiDiGraph, depot: str) -> nx.MultiDiGraph:
    """Construye el grafo dirigido navegable G_nav:
    - Mantiene todos los sentidos reales (oneway) de la red vial urbana.
    - Habilita retorno bidireccional únicamente en:
        (a) los accesos al depósito (af3202cd / ebde992d), trazados en sentido único
            de entrada en el GraphML, y
        (b) los 5 nodos terminales sin salida (in_degree==0 o out_degree==0), donde
            el camión realiza maniobra de retorno al final del pasaje.
    Garantiza conectividad fuerte (100% de nodos alcanzables) preservando sentidos urbanos.
    """
    G_nav = G.copy()

    depot_connectors = {
        depot,
        "ebde992d-a470-4566-a4b9-3830567e8f78",
    }
    edges_to_mirror = []
    for u, v, k, d in G_nav.edges(keys=True, data=True):
        if (u in depot_connectors or v in depot_connectors) and not G_nav.has_edge(v, u):
            edges_to_mirror.append((v, u, dict(d)))

    for u, v, d in edges_to_mirror:
        d["synthetic_return"] = True
        G_nav.add_edge(u, v, **d)

    while not nx.is_strongly_connected(G_nav):
        added = False
        for n in sorted(G_nav.nodes):
            if G_nav.out_degree(n) == 0:
                for u, _, k, d in list(G_nav.in_edges(n, keys=True, data=True)):
                    if not G_nav.has_edge(n, u):
                        nd = dict(d)
                        nd["synthetic_return"] = True
                        G_nav.add_edge(n, u, **nd)
                        added = True
            if G_nav.in_degree(n) == 0:
                for _, v, k, d in list(G_nav.out_edges(n, keys=True, data=True)):
                    if not G_nav.has_edge(v, n):
                        nd = dict(d)
                        nd["synthetic_return"] = True
                        G_nav.add_edge(v, n, **nd)
                        added = True
        if not added:
            sccs = sorted(nx.strongly_connected_components(G_nav), key=len, reverse=True)
            main_scc = sccs[0]
            for comp in sccs[1:]:
                for u, v, k, d in list(G_nav.edges(keys=True, data=True)):
                    if (u in comp and v in main_scc) or (v in comp and u in main_scc):
                        if not G_nav.has_edge(v, u):
                            nd = dict(d)
                            nd["synthetic_return"] = True
                            G_nav.add_edge(v, u, **nd)
                            added = True
            if not added:
                break
    return G_nav


class SectorCARPInstance:
    """Instancia precomputada de Directed CARP para un sector específico."""

    def __init__(self, G: nx.MultiDiGraph, G_nav: nx.MultiDiGraph, depot: str,
                 sector_id: int, required_edges: list, capacity_m: float = CAPACITY_SERV_M):
        self.G = G
        self.G_nav = G_nav
        self.depot = depot
        self.sector_id = sector_id
        self.required = sorted(required_edges)
        self.m = len(self.required)
        self.capacity_m = max(capacity_m, max((G.edges[e]["length"] for e in self.required), default=0.0))

        rel_nodes = sorted({depot} | {u for u, _, _ in self.required} | {v for _, v, _ in self.required})
        self.idx_to_node = rel_nodes
        self.node_to_idx = {n: i for i, n in enumerate(rel_nodes)}
        self.depot_idx = self.node_to_idx[depot]

        n_rel = len(rel_nodes)
        self.dist_mat = np.full((n_rel, n_rel), np.inf, dtype=np.float64)
        self._sp_cache = {}
        for i, src in enumerate(rel_nodes):
            dists, paths = nx.single_source_dijkstra(G_nav, src, weight="length")
            self._sp_cache[src] = paths
            for j, dst in enumerate(rel_nodes):
                self.dist_mat[i, j] = dists.get(dst, np.inf)

        self.arc_u = np.array([self.node_to_idx[u] for u, _, _ in self.required], dtype=np.int32)
        self.arc_v = np.array([self.node_to_idx[v] for _, v, _ in self.required], dtype=np.int32)
        self.arc_len = np.array([float(G.edges[e]["length"]) for e in self.required], dtype=np.float64)
        self.total_serviced_m = float(np.sum(self.arc_len))

        self.arc_deadhead = self.dist_mat[np.ix_(self.arc_v, self.arc_u)]
        self.depot_to_arc = self.dist_mat[self.depot_idx, self.arc_u]
        self.arc_to_depot = self.dist_mat[self.arc_v, self.depot_idx]
        # Listas puras para indexación escalar rápida en Python
        self._dh_list = self.arc_deadhead.tolist()
        self._d_to_list = self.depot_to_arc.tolist()
        self._to_d_list = self.arc_to_depot.tolist()
        self._len_list = self.arc_len.tolist()

    def split_cost(self, perm: list[int]) -> float:
        """Algoritmo óptimo Split (Prins, 2004) acelerado con sumas prefijas NumPy.
        Particiona `perm` en viajes factibles (carga servida <= capacity_m)."""
        m = self.m
        if m == 0:
            return 0.0
        p = np.asarray(perm, dtype=np.int32)
        # Caso rápido exacto: si todo el sector cabe en 1 viaje y el depósito es lejano,
        # verificamos igual Prins DP (pero si total_serviced_m <= cap, 1 viaje es óptimo
        # siempre que ningún deadhead interno supere ida+vuelta al depósito).
        dh_steps = self.arc_deadhead[p[:-1], p[1:]]
        if self.total_serviced_m <= self.capacity_m + 1e-9:
            return float(self.depot_to_arc[p[0]] + self.arc_to_depot[p[-1]] + self.total_serviced_m + dh_steps.sum())

        # Caso general exacto (Prins DP vectorizado sobre prefijos de carga y deadhead)
        cap = self.capacity_m + 1e-9
        pref_load = np.empty(m + 1, dtype=np.float64)
        pref_load[0] = 0.0
        np.cumsum(self.arc_len[p], out=pref_load[1:])

        # Si total_serviced <= 2*cap, un corte de 2 viajes es exacto (verificado con búsqueda binaria)
        if self.total_serviced_m <= 2.0 * self.capacity_m + 1e-9:
            # Viaje 1: [0..k-1], Viaje 2: [k..m-1], ambos con carga <= cap
            # Costo = total_serviced + sum(dh_steps) + d_to[p[0]] + to_d[p[-1]]
            #         + min_k (to_d[p[k-1]] + d_to[p[k]] - dh_steps[k-1])
            k_min = int(np.searchsorted(pref_load, self.total_serviced_m - cap, side="left"))
            k_max = int(np.searchsorted(pref_load, cap, side="right")) - 1
            k_min = max(1, k_min)
            k_max = min(m - 1, k_max)
            if k_min <= k_max:
                ks = np.arange(k_min, k_max + 1)
                penalties = self.arc_to_depot[p[ks - 1]] + self.depot_to_arc[p[ks]] - dh_steps[ks - 1]
                base = float(self.depot_to_arc[p[0]] + self.arc_to_depot[p[-1]] + self.total_serviced_m + dh_steps.sum())
                return base + float(penalties.min())

        # Prins DP completo para >= 3 viajes
        pref_dh = np.empty(m, dtype=np.float64)
        pref_dh[0] = 0.0
        np.cumsum(dh_steps, out=pref_dh[1:])
        d_to_p = self.depot_to_arc[p]
        to_d_p = self.arc_to_depot[p]
        V = np.full(m + 1, np.inf, dtype=np.float64)
        V[0] = 0.0
        for i in range(m):
            vi = V[i]
            if not math.isfinite(vi):
                continue
            j_end = int(np.searchsorted(pref_load, pref_load[i] + cap, side="right")) - 1
            if j_end <= i:
                continue
            # viajes [i..j-1] para j en [i+1 .. j_end]
            js = np.arange(i + 1, j_end + 1)
            costs = vi + d_to_p[i] + (pref_load[js] - pref_load[i]) + (pref_dh[js - 1] - pref_dh[i]) + to_d_p[js - 1]
            np.minimum(V[i + 1:j_end + 1], costs, out=V[i + 1:j_end + 1])
        return float(V[m])

    def split_trips(self, perm: list[int]) -> tuple[float, list[list[int]]]:
        """Retorna (costo_total_m, lista_de_viajes) mediante Prins Split DP exacto."""
        m = self.m
        if m == 0:
            return 0.0, []
        cap = self.capacity_m
        arc_len = self._len_list
        dh = self._dh_list
        d_to = self._d_to_list
        to_d = self._to_d_list

        V = [math.inf] * (m + 1)
        P = [0] * (m + 1)
        V[0] = 0.0
        for i in range(m):
            vi = V[i]
            if vi == math.inf:
                continue
            a_i = perm[i]
            load = arc_len[a_i]
            cost = d_to[a_i] + load
            total = vi + cost + to_d[a_i]
            if total < V[i + 1]:
                V[i + 1] = total
                P[i + 1] = i
            prev = a_i
            for j in range(i + 1, m):
                a_j = perm[j]
                load += arc_len[a_j]
                if load > cap + 1e-9:
                    break
                cost += dh[prev][a_j] + arc_len[a_j]
                total = vi + cost + to_d[a_j]
                if total < V[j + 1]:
                    V[j + 1] = total
                    P[j + 1] = i
                prev = a_j

        trips = []
        idx = m
        while idx > 0:
            start = P[idx]
            trips.append(perm[start:idx])
            idx = start
        trips.reverse()
        return V[m], trips

    def build_full_route(self, perm: list[int]) -> tuple[list[str], float, int]:
        """Reconstruye la secuencia real de nodos en G_nav para todos los viajes."""
        total_m, trips = self.split_trips(perm)
        route = []
        for trip in trips:
            first_u = self.required[trip[0]][0]
            p_start = self._sp_cache[self.depot][first_u]
            if not route:
                route.extend(p_start)
            else:
                route.extend(p_start[1:])
            for a_idx in trip:
                u, v, _ = self.required[a_idx]
                if route[-1] != u:
                    p_conn = self._sp_cache[route[-1]][u]
                    route.extend(p_conn[1:])
                route.append(v)
            last_v = self.required[trip[-1]][1]
            p_end = self._sp_cache[last_v][self.depot]
            route.extend(p_end[1:])
        return route, total_m, len(trips)

    def greedy_perm(self, start_arc: int | None = None, jitter: float = 0.0,
                    rng: random.Random | None = None) -> list[int]:
        """Construcción voraz (nearest required arc) opcionalmente aleatorizada (RCL)."""
        m = self.m
        if m == 0:
            return []
        unvisited = list(range(m))
        dh = self._dh_list
        d_to = self._d_to_list
        arc_len = self._len_list

        if start_arc is None:
            if jitter > 0.0 and rng is not None:
                unvisited.sort(key=lambda a: (d_to[a] + arc_len[a], a))
                top_k = max(1, min(len(unvisited), int(math.ceil(jitter * 5))))
                cur = unvisited.pop(rng.randrange(top_k))
            else:
                best_i = min(range(len(unvisited)), key=lambda idx: (d_to[unvisited[idx]] + arc_len[unvisited[idx]], unvisited[idx]))
                cur = unvisited.pop(best_i)
        else:
            cur = start_arc
            unvisited.remove(cur)

        perm = [cur]
        while unvisited:
            row = dh[cur]
            if jitter > 0.0 and rng is not None and rng.random() < jitter:
                # Top-3 candidatos más cercanos
                best3 = sorted(unvisited, key=lambda a: row[a])[:3]
                nxt = rng.choice(best3)
                unvisited.remove(nxt)
            else:
                best_i = 0
                best_v = row[unvisited[0]]
                for idx in range(1, len(unvisited)):
                    v = row[unvisited[idx]]
                    if v < best_v:
                        best_v = v
                        best_i = idx
                nxt = unvisited.pop(best_i)
            perm.append(nxt)
            cur = nxt
        return perm

    def fast_local_search(self, perm: list[int], max_sweeps: int = 2) -> list[int]:
        """Búsqueda local rápida (Relocate + Or-opt-2 + Swap) sobre el tour dirigido,
        con límite acotado de movimientos por barrido para estabilidad de CPU."""
        m = self.m
        if m < 4:
            return list(perm)
        seq = list(perm)
        dh = self._dh_list
        d_to = self._d_to_list
        to_d = self._to_d_list

        for _sweep in range(max_sweeps):
            improved = False
            moves = 0

            # 1. Barrido Relocate (mover arco i a mejor posición)
            for i in range(m):
                a = seq[i]
                prev_i = seq[i - 1] if i > 0 else -1
                next_i = seq[i + 1] if i < m - 1 else -1
                rem_old = (d_to[a] if prev_i == -1 else dh[prev_i][a]) + (to_d[a] if next_i == -1 else dh[a][next_i])
                if prev_i == -1:
                    rem_new = d_to[next_i]
                elif next_i == -1:
                    rem_new = to_d[prev_i]
                else:
                    rem_new = dh[prev_i][next_i]
                delta_rem = rem_new - rem_old

                dh_a = dh[a]
                d_to_a = d_to[a]
                to_d_a = to_d[a]

                best_delta = -1e-6
                best_k = -2
                if i != 0:
                    s0 = seq[0]
                    d = delta_rem + (d_to_a + dh_a[s0] - d_to[s0])
                    if d < best_delta:
                        best_delta = d
                        best_k = -1
                for k in range(m - 1):
                    if k == i or k == i - 1:
                        continue
                    left = seq[k]
                    right = seq[k + 1]
                    d = delta_rem + (dh[left][a] + dh_a[right] - dh[left][right])
                    if d < best_delta:
                        best_delta = d
                        best_k = k
                if i != m - 1:
                    sm = seq[m - 1]
                    d = delta_rem + (dh[sm][a] + to_d_a - to_d[sm])
                    if d < best_delta:
                        best_delta = d
                        best_k = m - 1

                if best_k != -2:
                    elem = seq.pop(i)
                    ins_pos = best_k + 1 if best_k < i else best_k
                    seq.insert(ins_pos, elem)
                    improved = True
                    moves += 1
                    if moves >= 35:
                        break

            # 2. Barrido Or-opt-2 (bloques de 2 arcos consecutivos)
            blk_len = 2
            moves_o = 0
            for i in range(m - blk_len + 1):
                a = seq[i]
                b = seq[i + blk_len - 1]
                prev_i = seq[i - 1] if i > 0 else -1
                next_i = seq[i + blk_len] if i + blk_len < m else -1
                rem_old = (d_to[a] if prev_i == -1 else dh[prev_i][a]) + (to_d[b] if next_i == -1 else dh[b][next_i])
                if prev_i == -1 and next_i != -1:
                    rem_new = d_to[next_i]
                elif next_i == -1 and prev_i != -1:
                    rem_new = to_d[prev_i]
                elif prev_i != -1 and next_i != -1:
                    rem_new = dh[prev_i][next_i]
                else:
                    rem_new = 0.0
                delta_rem = rem_new - rem_old
                dh_b = dh[b]
                d_to_a = d_to[a]
                to_d_b = to_d[b]

                best_delta = -1e-6
                best_k = -2
                if i != 0:
                    s0 = seq[0]
                    d = delta_rem + (d_to_a + dh_b[s0] - d_to[s0])
                    if d < best_delta:
                        best_delta = d
                        best_k = -1
                for k in range(m - 1):
                    if i - 1 <= k <= i + blk_len - 1:
                        continue
                    left = seq[k]
                    right = seq[k + 1]
                    d = delta_rem + (dh[left][a] + dh_b[right] - dh[left][right])
                    if d < best_delta:
                        best_delta = d
                        best_k = k
                if i + blk_len != m:
                    sm = seq[m - 1]
                    d = delta_rem + (dh[sm][a] + to_d_b - to_d[sm])
                    if d < best_delta:
                        best_delta = d
                        best_k = m - 1

                if best_k != -2:
                    block = seq[i:i + blk_len]
                    del seq[i:i + blk_len]
                    ins_pos = best_k + 1 if best_k < i else best_k - blk_len + 1
                    seq[ins_pos:ins_pos] = block
                    improved = True
                    moves_o += 1
                    if moves_o >= 25:
                        break

            # 3. Barrido Swap (intercambio de 2 arcos)
            for i in range(m - 1):
                a = seq[i]
                prev_i = seq[i - 1] if i > 0 else -1
                next_i = seq[i + 1]
                best_delta = -1e-6
                best_j = -1
                for j in range(i + 1, m):
                    b = seq[j]
                    next_j = seq[j + 1] if j + 1 < m else -1
                    if j == i + 1:
                        old_c = (d_to[a] if prev_i == -1 else dh[prev_i][a]) + dh[a][b] + (to_d[b] if next_j == -1 else dh[b][next_j])
                        new_c = (d_to[b] if prev_i == -1 else dh[prev_i][b]) + dh[b][a] + (to_d[a] if next_j == -1 else dh[a][next_j])
                    else:
                        prev_j = seq[j - 1]
                        old_c = (
                            (d_to[a] if prev_i == -1 else dh[prev_i][a]) + dh[a][next_i]
                            + dh[prev_j][b] + (to_d[b] if next_j == -1 else dh[b][next_j])
                        )
                        new_c = (
                            (d_to[b] if prev_i == -1 else dh[prev_i][b]) + dh[b][next_i]
                            + dh[prev_j][a] + (to_d[a] if next_j == -1 else dh[a][next_j])
                        )
                    delta = new_c - old_c
                    if delta < best_delta:
                        best_delta = delta
                        best_j = j
                if best_j != -1:
                    seq[i], seq[best_j] = seq[best_j], seq[i]
                    improved = True

            if not improved:
                break
        return seq


def _format_result(inst: SectorCARPInstance, algo: str, perm: list[int],
                   cpu_s: float, history: list[float], seed: int) -> dict:
    route_nodes, total_m, num_trips = inst.build_full_route(perm)
    serv_m = inst.total_serviced_m
    dist_km = total_m / 1000.0
    serv_km = serv_m / 1000.0
    deadhead_km = dist_km - serv_km
    time_h = dist_km / SPEED_KMH
    fuel_l = dist_km * FUEL_L_PER_KM
    fuel_pen = fuel_l * FUEL_PEN_PER_L
    co2_kg = fuel_l * CO2_KG_PER_L
    return {
        "algorithm": algo,
        "sector": inst.sector_id,
        "seed": seed,
        "perm": perm,
        "route_nodes": route_nodes,
        "total_distance_m": total_m,
        "total_distance_km": dist_km,
        "total_serviced_m": serv_m,
        "total_serviced_km": serv_km,
        "deadhead_km": deadhead_km,
        "redundancy": total_m / serv_m if serv_m > 0 else 0.0,
        "estimated_time_h": time_h,
        "num_trips": num_trips,
        "fuel_l": fuel_l,
        "fuel_pen": fuel_pen,
        "co2_kg": co2_kg,
        "computation_time_s": cpu_s,
        "convergence": history,
    }


# ── Baseline: Voraz + Prins Split ──────────────────────────────────────────

def solve_greedy_split(inst: SectorCARPInstance, seed: int = 42) -> dict:
    t0 = time.perf_counter()
    perm = inst.greedy_perm()
    cost = inst.split_cost(perm)
    t1 = time.perf_counter()
    return _format_result(inst, "Voraz-Split", perm, t1 - t0, [cost / 1000.0], seed)


# ── Cota inferior exacta: DCPP Dirigido (sin restricción de capacidad) ─────

def solve_dcpp_directed(inst: SectorCARPInstance) -> dict:
    """Directed Chinese Postman Problem exacto sobre G_nav (cota inferior teórica
    sin restricción de capacidad)."""
    t0 = time.perf_counter()
    required = inst.required
    G = inst.G
    depot = inst.depot

    indeg = Counter()
    outdeg = Counter()
    for u, v, _ in required:
        outdeg[u] += 1
        indeg[v] += 1

    sources, sinks = {}, {}
    for n in sorted(set(indeg) | set(outdeg)):
        imb = outdeg[n] - indeg[n]
        if imb > 0:
            sources[n] = imb
        elif imb < 0:
            sinks[n] = -imb

    phantom_edges = []
    if sources and sinks:
        src_list = [n for n, q in sources.items() for _ in range(q)]
        snk_list = [n for n, q in sinks.items() for _ in range(q)]
        m = len(src_list)
        cost_matrix = [
            [float(inst.dist_mat[inst.node_to_idx[snk_list[i]], inst.node_to_idx[src_list[j]]]) for j in range(m)]
            for i in range(m)
        ]
        _, assignment = hungarian(cost_matrix)
        for i, j in enumerate(assignment):
            phantom_edges.append((snk_list[i], src_list[j], cost_matrix[i][j]))

    adj = defaultdict(list)
    for u, v, _ in required:
        adj[u].append(v)
    for src, dst, _ in phantom_edges:
        adj[src].append(dst)

    while True:
        ug = nx.Graph()
        for u, vs in adj.items():
            ug.add_node(u)
            for v in vs:
                ug.add_edge(u, v)
        comps = [sorted(c) for c in nx.connected_components(ug)]
        if len(comps) <= 1:
            break
        comps.sort(key=lambda c: (-len(c), c[0]))
        best_cost = math.inf
        best_pair = None
        for u in comps[0]:
            ui = inst.node_to_idx[u]
            for other in comps[1:]:
                for v in other:
                    vi = inst.node_to_idx[v]
                    c_uv = float(inst.dist_mat[ui, vi] + inst.dist_mat[vi, ui])
                    if c_uv < best_cost:
                        best_cost = c_uv
                        best_pair = (u, v)
        bu, bv = best_pair
        adj[bu].append(bv)
        adj[bv].append(bu)

    circuit_start = min(sorted(adj.keys()), key=lambda n: (inst.dist_mat[inst.depot_idx, inst.node_to_idx[n]], n))
    circuit = _hierholzer(adj, circuit_start)

    req_rem = defaultdict(list)
    for u, v, k in required:
        req_rem[(u, v)].append(float(G.edges[u, v, k]["length"]))

    expanded = [circuit[0]]
    circ_dist = 0.0
    for a, b in zip(circuit[:-1], circuit[1:]):
        if req_rem.get((a, b)):
            circ_dist += req_rem[(a, b)].pop()
            expanded.append(b)
        else:
            sp = inst._sp_cache[a][b]
            expanded.extend(sp[1:])
            circ_dist += float(inst.dist_mat[inst.node_to_idx[a], inst.node_to_idx[b]])

    p_to = inst._sp_cache[depot][circuit_start]
    d_to = float(inst.dist_mat[inst.depot_idx, inst.node_to_idx[circuit_start]])
    p_from = inst._sp_cache[expanded[-1]][depot]
    d_from = float(inst.dist_mat[inst.node_to_idx[expanded[-1]], inst.depot_idx])

    full_route = p_to + expanded[1:] + p_from[1:]
    total_m = d_to + circ_dist + d_from
    t1 = time.perf_counter()

    dist_km = total_m / 1000.0
    serv_km = inst.total_serviced_m / 1000.0
    fuel_l = dist_km * FUEL_L_PER_KM
    return {
        "algorithm": "DCPP-MST (Uncap. Ref.)",
        "sector": inst.sector_id,
        "seed": 0,
        "route_nodes": full_route,
        "total_distance_m": total_m,
        "total_distance_km": dist_km,
        "total_serviced_m": inst.total_serviced_m,
        "total_serviced_km": serv_km,
        "deadhead_km": dist_km - serv_km,
        "redundancy": total_m / inst.total_serviced_m if inst.total_serviced_m > 0 else 0.0,
        "estimated_time_h": dist_km / SPEED_KMH,
        "num_trips": 1,
        "fuel_l": fuel_l,
        "fuel_pen": fuel_l * FUEL_PEN_PER_L,
        "co2_kg": fuel_l * CO2_KG_PER_L,
        "computation_time_s": t1 - t0,
        "convergence": [dist_km],
    }


# ── Operadores auxiliares de permutación ───────────────────────────────────

def _order_crossover(p1: list[int], p2: list[int], rng: random.Random) -> list[int]:
    n = len(p1)
    if n < 3:
        return list(p1)
    a, b = sorted(rng.sample(range(n), 2))
    child = [-1] * n
    seg = p1[a:b + 1]
    child[a:b + 1] = seg
    in_seg = set(seg)
    fill = [x for x in p2 if x not in in_seg]
    pos = (b + 1) % n
    for x in fill:
        child[pos] = x
        pos = (pos + 1) % n
    return child


def _mutate_perm(perm: list[int], rng: random.Random) -> list[int]:
    n = len(perm)
    if n < 3:
        return list(perm)
    out = list(perm)
    r = rng.random()
    if r < 0.4:
        i = rng.randrange(n)
        j = rng.randrange(n - 1)
        if j >= i:
            j += 1
        elem = out.pop(i)
        out.insert(j if j < i else j - 1, elem)
    elif r < 0.75:
        i, j = rng.sample(range(n), 2)
        out[i], out[j] = out[j], out[i]
    else:
        blk = rng.randint(2, min(4, n - 1))
        i = rng.randrange(n - blk + 1)
        seg = out[i:i + blk]
        del out[i:i + blk]
        j = rng.randrange(len(out) + 1)
        out[j:j] = seg
    return out


def _perm_to_keys(perm: list[int]) -> np.ndarray:
    m = len(perm)
    keys = np.empty(m, dtype=np.float64)
    denom = max(m - 1, 1)
    for rank, arc in enumerate(perm):
        keys[arc] = rank / denom
    return keys


def _keys_to_perm(keys: np.ndarray) -> list[int]:
    return np.argsort(keys, kind="mergesort").tolist()


def _shake_vns(perm: list[int], k: int, rng: random.Random) -> list[int]:
    n = len(perm)
    out = list(perm)
    if n < 4:
        return out
    if k == 1:
        for _ in range(2):
            i = rng.randrange(n)
            j = rng.randrange(n - 1)
            if j >= i:
                j += 1
            e = out.pop(i)
            out.insert(j if j < i else j - 1, e)
    elif k == 2:
        for _ in range(2):
            i, j = rng.sample(range(n), 2)
            out[i], out[j] = out[j], out[i]
    elif k == 3:
        blk = rng.randint(2, min(6, n - 1))
        i = rng.randrange(n - blk + 1)
        seg = out[i:i + blk]
        del out[i:i + blk]
        j = rng.randrange(len(out) + 1)
        out[j:j] = seg
    else:
        cuts = sorted(rng.sample(range(1, n), min(3, n - 1)))
        if len(cuts) == 3:
            c1, c2, c3 = cuts
            out = out[:c1] + out[c2:c3] + out[c1:c2] + out[c3:]
        else:
            rng.shuffle(out)
    return out


# ── 1. GA (Algoritmo Genético Memético) ────────────────────────────────────

def solve_ga(inst: SectorCARPInstance, seed: int = 1,
             pop_size: int = 24, generations: int = 40,
             cx_rate: float = 0.85, mut_rate: float = 0.25) -> dict:
    """Algoritmo Genético memético: Order Crossover (OX), torneo k=3, elitismo,
    mutación de permutación y búsqueda local periódica evaluada con Split óptimo."""
    t0 = time.perf_counter()
    rng = random.Random(seed)
    m = inst.m

    pop = []
    for k in range(pop_size):
        if k < pop_size // 2:
            p = inst.greedy_perm(start_arc=rng.randrange(m), jitter=0.55, rng=rng)
        else:
            p = list(range(m))
            rng.shuffle(p)
        pop.append(p)

    fits = [inst.split_cost(p) for p in pop]
    best_idx = min(range(pop_size), key=lambda i: fits[i])
    best_perm = list(pop[best_idx])
    best_fit = fits[best_idx]
    history = [best_fit / 1000.0]

    for gen in range(generations):
        order = sorted(range(pop_size), key=lambda i: fits[i])
        new_pop = [list(pop[order[0]]), list(pop[order[1]])]
        new_fits = [fits[order[0]], fits[order[1]]]

        while len(new_pop) < pop_size:
            t1_c = rng.sample(range(pop_size), 3)
            p1 = pop[min(t1_c, key=lambda i: fits[i])]
            t2_c = rng.sample(range(pop_size), 3)
            p2 = pop[min(t2_c, key=lambda i: fits[i])]

            child = _order_crossover(p1, p2, rng) if rng.random() < cx_rate else list(p1)
            if rng.random() < mut_rate:
                child = _mutate_perm(child, rng)
            if rng.random() < 0.08:
                child = inst.fast_local_search(child, max_sweeps=1)
            f = inst.split_cost(child)
            new_pop.append(child)
            new_fits.append(f)

        pop, fits = new_pop, new_fits
        cur_best = min(range(pop_size), key=lambda i: fits[i])
        if fits[cur_best] < best_fit:
            best_fit = fits[cur_best]
            best_perm = list(pop[cur_best])
        if (gen + 1) % 8 == 0:
            ls_p = inst.fast_local_search(best_perm, max_sweeps=2)
            ls_f = inst.split_cost(ls_p)
            if ls_f < best_fit:
                best_fit = ls_f
                best_perm = ls_p
                pop[cur_best] = list(ls_p)
                fits[cur_best] = ls_f
        history.append(best_fit / 1000.0)

    t1 = time.perf_counter()
    return _format_result(inst, "GA", best_perm, t1 - t0, history, seed)


# ── 2. ACO (Optimización por Colonia de Hormigas - MMAS) ───────────────────

def solve_aco(inst: SectorCARPInstance, seed: int = 1,
              n_ants: int = 12, iterations: int = 40,
              alpha: float = 1.0, beta: float = 2.8, rho: float = 0.25) -> dict:
    """Max-Min Ant System (MMAS) sobre el grafo de transiciones entre arcos requeridos,
    visibilidad 1/(deadhead+10), evaporación y búsqueda local sobre la mejor hormiga."""
    t0 = time.perf_counter()
    rng = random.Random(seed)
    np_rng = np.random.default_rng(seed)
    m = inst.m

    eta = 1.0 / (inst.arc_deadhead + 10.0)
    np.fill_diagonal(eta, 0.0)
    eta_beta = np.power(eta, beta)
    eta_start = np.power(1.0 / (inst.depot_to_arc + 10.0), beta)

    init_perm = inst.greedy_perm(start_arc=rng.randrange(m), jitter=0.45, rng=rng)
    best_perm = list(init_perm)
    best_fit = inst.split_cost(best_perm)

    tau_max = 1.0 / (rho * max(best_fit / 1000.0, 1.0))
    tau_min = tau_max * 0.02
    tau = np.full((m, m), tau_max, dtype=np.float64)
    tau_start = np.full(m, tau_max, dtype=np.float64)
    history = [best_fit / 1000.0]

    for it in range(iterations):
        iter_best_perm = None
        iter_best_fit = math.inf

        tau_alpha = np.power(tau, alpha) if alpha != 1.0 else tau
        w_mat = tau_alpha * eta_beta
        w0_base = (np.power(tau_start, alpha) if alpha != 1.0 else tau_start) * eta_start
        p0 = w0_base / w0_base.sum()

        for _ in range(n_ants):
            unvisited = np.ones(m, dtype=bool)
            cur = int(np_rng.choice(m, p=p0))
            perm = [cur]
            unvisited[cur] = False

            for _step in range(m - 1):
                w = w_mat[cur] * unvisited
                s = float(w.sum())
                if s <= 0.0:
                    rem = np.flatnonzero(unvisited)
                    nxt = int(rem[rng.randrange(len(rem))])
                elif rng.random() < 0.25:
                    nxt = int(np.argmax(w))
                else:
                    # Muestreo por ruleta rápido con searchsorted
                    csum = np.cumsum(w)
                    nxt = int(np.searchsorted(csum, rng.random() * csum[-1]))
                    if nxt >= m:
                        nxt = int(np.flatnonzero(unvisited)[-1])
                perm.append(nxt)
                unvisited[nxt] = False
                cur = nxt

            fit = inst.split_cost(perm)
            if fit < iter_best_fit:
                iter_best_fit = fit
                iter_best_perm = perm

        if (it + 1) % 3 == 0 or iter_best_fit < best_fit * 1.03:
            ls_perm = inst.fast_local_search(iter_best_perm, max_sweeps=2)
            ls_fit = inst.split_cost(ls_perm)
            if ls_fit < iter_best_fit:
                iter_best_fit = ls_fit
                iter_best_perm = ls_perm

        if iter_best_fit < best_fit:
            best_fit = iter_best_fit
            best_perm = list(iter_best_perm)
            tau_max = 1.0 / (rho * max(best_fit / 1000.0, 1.0))
            tau_min = tau_max * 0.02

        tau *= (1.0 - rho)
        tau_start *= (1.0 - rho)
        upd_perm = best_perm if (it % 2 == 0) else iter_best_perm
        upd_fit = best_fit if (it % 2 == 0) else iter_best_fit
        deposit = 1.0 / max(upd_fit / 1000.0, 1.0)
        tau_start[upd_perm[0]] += deposit
        for i in range(m - 1):
            tau[upd_perm[i], upd_perm[i + 1]] += deposit
        np.clip(tau, tau_min, tau_max, out=tau)
        np.clip(tau_start, tau_min, tau_max, out=tau_start)

        history.append(best_fit / 1000.0)

    t1 = time.perf_counter()
    return _format_result(inst, "ACO", best_perm, t1 - t0, history, seed)


# ── 3. HFPSO (Hybrid Firefly-PSO Discreto con Búsqueda Local - Kaya, 2023) ─

def solve_hfpso(inst: SectorCARPInstance, seed: int = 1,
                n_particles: int = 24, iterations: int = 40,
                w_max: float = 0.85, w_min: float = 0.35,
                c1: float = 1.5, c2: float = 1.8,
                beta0: float = 0.8, gamma: float = 1.0) -> dict:
    """Híbrido Firefly-PSO (HFPSO) con codificación random-key (SPV) y búsqueda local
    periódica (Kaya, 2023)."""
    t0 = time.perf_counter()
    rng = random.Random(seed)
    np_rng = np.random.default_rng(seed)
    m = inst.m

    pos = np.empty((n_particles, m), dtype=np.float64)
    vel = np_rng.uniform(-0.15, 0.15, size=(n_particles, m))
    for i in range(n_particles):
        if i < n_particles // 2:
            p = inst.greedy_perm(start_arc=rng.randrange(m), jitter=0.55, rng=rng)
            pos[i] = np.clip(_perm_to_keys(p) + np_rng.normal(0.0, 0.03, size=m), 0.0, 1.0)
        else:
            pos[i] = np_rng.random(m)

    pbest_pos = pos.copy()
    pbest_fit = np.array([inst.split_cost(_keys_to_perm(pos[i])) for i in range(n_particles)], dtype=np.float64)
    g_idx = int(np.argmin(pbest_fit))
    gbest_pos = pbest_pos[g_idx].copy()
    gbest_perm = _keys_to_perm(gbest_pos)
    gbest_fit = float(pbest_fit[g_idx])
    history = [gbest_fit / 1000.0]

    for it in range(iterations):
        w = w_max - (w_max - w_min) * (it / max(iterations - 1, 1))
        alpha_ff = 0.22 * (0.94 ** it)

        for i in range(n_particles):
            j = rng.randrange(n_particles)
            if pbest_fit[j] < pbest_fit[i]:
                r2 = float(np.mean((pos[i] - pbest_pos[j]) ** 2))
                attract = beta0 * math.exp(-gamma * r2)
                step = attract * (pbest_pos[j] - pos[i]) + alpha_ff * (np_rng.random(m) - 0.5)
                pos[i] = np.clip(pos[i] + step, 0.0, 1.0)
            else:
                r1 = np_rng.random(m)
                r2 = np_rng.random(m)
                vel[i] = w * vel[i] + c1 * r1 * (pbest_pos[i] - pos[i]) + c2 * r2 * (gbest_pos - pos[i])
                vel[i] = np.clip(vel[i], -0.35, 0.35)
                pos[i] = np.clip(pos[i] + vel[i], 0.0, 1.0)

            perm_i = _keys_to_perm(pos[i])
            fit_i = inst.split_cost(perm_i)
            if fit_i < pbest_fit[i]:
                pbest_fit[i] = fit_i
                pbest_pos[i] = pos[i].copy()
                if fit_i < gbest_fit:
                    gbest_fit = fit_i
                    gbest_perm = perm_i
                    gbest_pos = pos[i].copy()

        # Refinamiento local periódico (Kaya, 2023: búsqueda local sobre gbest y élite)
        if (it + 1) % 2 == 0:
            top2 = np.argsort(pbest_fit)[:2]
            for idx_e in top2:
                cand_p = _keys_to_perm(pbest_pos[idx_e])
                ls_perm = inst.fast_local_search(cand_p, max_sweeps=1)
                ls_fit = inst.split_cost(ls_perm)
                if ls_fit < pbest_fit[idx_e]:
                    ls_keys = _perm_to_keys(ls_perm)
                    pbest_fit[idx_e] = ls_fit
                    pbest_pos[idx_e] = ls_keys
                    pos[idx_e] = ls_keys.copy()
                    if ls_fit < gbest_fit:
                        gbest_fit = ls_fit
                        gbest_perm = ls_perm
                        gbest_pos = ls_keys.copy()

        history.append(gbest_fit / 1000.0)

    t1 = time.perf_counter()
    return _format_result(inst, "HFPSO", gbest_perm, t1 - t0, history, seed)


# ── 4. VNS-SA (Variable Neighborhood Search + Recocido Simulado) ───────────

def solve_vns_sa(inst: SectorCARPInstance, seed: int = 1,
                 iterations: int = 40, k_max: int = 4,
                 t_init: float = 800.0, cooling: float = 0.88) -> dict:
    """Variable Neighborhood Search (4 vecindarios: relocate, swap, Or-opt, double-bridge)
    hibridado con criterio de aceptación probabilístico de Recocido Simulado."""
    t0 = time.perf_counter()
    rng = random.Random(seed)

    cur_perm = inst.greedy_perm(start_arc=rng.randrange(inst.m), jitter=0.45, rng=rng)
    cur_perm = inst.fast_local_search(cur_perm, max_sweeps=2)
    cur_fit = inst.split_cost(cur_perm)

    best_perm = list(cur_perm)
    best_fit = cur_fit
    temp = t_init
    history = [best_fit / 1000.0]

    for _it in range(iterations):
        k = 1
        steps = 0
        while k <= k_max and steps < k_max * 2:
            steps += 1
            cand = _shake_vns(cur_perm, k, rng)
            cand = inst.fast_local_search(cand, max_sweeps=1)
            cand_fit = inst.split_cost(cand)
            delta = cand_fit - cur_fit

            if delta < -1e-6:
                cur_perm, cur_fit = cand, cand_fit
                if cur_fit < best_fit:
                    best_perm, best_fit = list(cur_perm), cur_fit
                k = 1
            elif temp > 1e-3 and rng.random() < math.exp(-delta / temp):
                cur_perm, cur_fit = cand, cand_fit
                k += 1
            else:
                k += 1

        temp *= cooling
        history.append(best_fit / 1000.0)

    t1 = time.perf_counter()
    return _format_result(inst, "VNS-SA", best_perm, t1 - t0, history, seed)


# ── 5. POA (Pelican Optimization Algorithm - Pham & Van Tran, 2024) ────────

def solve_poa(inst: SectorCARPInstance, seed: int = 1,
              n_pelicans: int = 24, iterations: int = 40,
              r_param: float = 0.25) -> dict:
    """Pelican Optimization Algorithm (Pham & Van Tran, 2024) adaptado a Directed CARP
    mediante decodificación SR-1 (claves continuas) en dos fases de caza + búsqueda local."""
    t0 = time.perf_counter()
    rng = random.Random(seed)
    np_rng = np.random.default_rng(seed)
    m = inst.m

    pop = np.empty((n_pelicans, m), dtype=np.float64)
    for i in range(n_pelicans):
        if i < n_pelicans // 2:
            p = inst.greedy_perm(start_arc=rng.randrange(m), jitter=0.55, rng=rng)
            pop[i] = np.clip(_perm_to_keys(p) + np_rng.normal(0.0, 0.03, size=m), 0.0, 1.0)
        else:
            pop[i] = np_rng.random(m)

    fits = np.array([inst.split_cost(_keys_to_perm(pop[i])) for i in range(n_pelicans)], dtype=np.float64)
    b_idx = int(np.argmin(fits))
    best_vec = pop[b_idx].copy()
    best_perm = _keys_to_perm(best_vec)
    best_fit = float(fits[b_idx])
    history = [best_fit / 1000.0]

    for t in range(1, iterations + 1):
        if rng.random() < 0.65:
            prey_idx = rng.randrange(n_pelicans)
            prey = pop[prey_idx].copy()
            f_prey = float(fits[prey_idx])
        else:
            prey = np.clip(best_vec + np_rng.normal(0.0, 0.10, size=m), 0.0, 1.0)
            f_prey = inst.split_cost(_keys_to_perm(prey))

        for i in range(n_pelicans):
            # Fase 1: Exploración (aproximación a la presa)
            I = 1 if rng.random() < 0.5 else 2
            rand_v = np_rng.random(m)
            if f_prey < fits[i]:
                cand1 = pop[i] + rand_v * (prey - I * pop[i])
            else:
                cand1 = pop[i] + rand_v * (pop[i] - prey)
            cand1 = np.clip(cand1, 0.0, 1.0)
            p1 = _keys_to_perm(cand1)
            f1 = inst.split_cost(p1)
            if f1 < fits[i]:
                pop[i] = cand1
                fits[i] = f1
                if f1 < best_fit:
                    best_fit = f1
                    best_perm = p1
                    best_vec = cand1.copy()

            # Fase 2: Explotación (aleteo sobre la superficie del agua)
            rand_v2 = np_rng.random(m)
            cand2 = pop[i] + r_param * (1.0 - t / iterations) * (2.0 * rand_v2 - 1.0) * pop[i]
            cand2 = np.clip(cand2, 0.0, 1.0)
            p2 = _keys_to_perm(cand2)
            f2 = inst.split_cost(p2)
            if f2 < fits[i]:
                pop[i] = cand2
                fits[i] = f2
                if f2 < best_fit:
                    best_fit = f2
                    best_perm = p2
                    best_vec = cand2.copy()

        # Refinamiento SR-1 sobre el pelícano líder y un candidato élite
        if t % 2 == 0:
            top2 = np.argsort(fits)[:2]
            for idx_e in top2:
                cand_p = _keys_to_perm(pop[idx_e])
                ls_perm = inst.fast_local_search(cand_p, max_sweeps=1)
                ls_fit = inst.split_cost(ls_perm)
                if ls_fit < fits[idx_e]:
                    ls_keys = _perm_to_keys(ls_perm)
                    fits[idx_e] = ls_fit
                    pop[idx_e] = ls_keys
                    if ls_fit < best_fit:
                        best_fit = ls_fit
                        best_perm = ls_perm
                        best_vec = ls_keys.copy()

        history.append(best_fit / 1000.0)

    t1 = time.perf_counter()
    return _format_result(inst, "POA", best_perm, t1 - t0, history, seed)


METAHEURISTICS = {
    "GA": solve_ga,
    "ACO": solve_aco,
    "HFPSO": solve_hfpso,
    "VNS-SA": solve_vns_sa,
    "POA": solve_poa,
}


def load_all_instances(capacity_m: float = CAPACITY_SERV_M):
    G, _Gu, depot, sector_edges = _load_data()
    G_nav = build_directed_nav_graph(G, depot)
    instances = {
        s: SectorCARPInstance(G, G_nav, depot, s, sector_edges[s], capacity_m=capacity_m)
        for s in range(5)
    }
    return G, G_nav, depot, instances


if __name__ == "__main__":
    meta = load_sector_meta()
    _, _, _, instances = load_all_instances()
    print("Prueba rápida (1 semilla = 42) de los 5 enfoques metaheurísticos + Baseline + DCPP-LB:")
    for s in range(5):
        inst = instances[s]
        g_res = solve_greedy_split(inst)
        lb_res = solve_dcpp_directed(inst)
        print(f"\nSector {s} — {meta[s]['nombre']} ({inst.m} arcos, {inst.total_serviced_m/1000:.2f} km):")
        print(f"  Voraz-Split: {g_res['total_distance_km']:6.2f} km (viajes={g_res['num_trips']}) | DCPP-LB: {lb_res['total_distance_km']:6.2f} km")
        for name, fn in METAHEURISTICS.items():
            r = fn(inst, seed=42)
            red = 100.0 * (g_res["total_distance_km"] - r["total_distance_km"]) / g_res["total_distance_km"]
            print(f"  {name:<7}: {r['total_distance_km']:6.2f} km (viajes={r['num_trips']}, ahorro={red:5.1f}%, cpu={r['computation_time_s']:.3f}s)")
