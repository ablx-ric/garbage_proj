"""
Dashboard Streamlit para la toma de decisiones sobre la recolección de residuos.

Diseño según docs/Diseno_de_dashboards.pptx (nivel estratégico):
  Audiencia: autoridades municipales (sin formación técnica en ruteo).
  Decisión:  ¿conviene planificar las rutas de recolección y dónde actuar primero?
  Preguntas: 1) ¿Cuánto dinero ahorra la municipalidad?          -> KPIs + titular
             2) ¿En qué zonas se ahorra más?                       -> barras por zona (centro)
             3) ¿Qué zonas no se terminan en un turno?             -> horas vs turno (derecha)
             4) ¿En qué se basa? (respaldo de la investigación)    -> sección técnica plegada
  Lenguaje:  sin nombres de algoritmos en la vista principal. "Ruta planificada" = el
             algoritmo con menor distancia total; "ruta sin planificar" = Voraz (ir siempre
             a la calle pendiente más cercana), usado como referencia.
  Costos:    el proyecto no tiene datos de costos; son supuestos editables en la barra
             lateral que la municipalidad debe reemplazar con sus valores reales.

Lee el mismo Excel que Power BI (outputs/powerbi/rutas_chachapoyas.xlsx). Si no
existe, generarlo con: python src/exportar_powerbi.py

Uso: streamlit run src/dashboard.py
"""
import os
from collections import Counter

import altair as alt
import pandas as pd
import pydeck as pdk
import streamlit as st
from shapely.wkt import loads as wkt_loads

EXCEL_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "outputs", "powerbi",
                          "rutas_chachapoyas.xlsx")
ID_COLS = {"nodo_id": str, "nodo_origen": str, "nodo_destino": str, "edge_id": str}

REFERENCIA = "Voraz"   # ruta sin planificar
TURNO_H = 8            # supuesto: duración de un turno de trabajo
PASADAS_ALERTA = 3     # tramos recorridos este número de veces o más se resaltan

# Supuestos de costo por defecto (valores referenciales, editables en la barra lateral)
COSTOS_DEFECTO = {
    "costo_km": 2.50,      # S/ por km: combustible + mantenimiento del camión
    "costo_hora": 40.0,    # S/ por hora: chofer + ayudantes
    "dias_semana": 6,      # vueltas completas a la ciudad por semana
}

DESCRIPCION_METODO = {
    "Voraz": "Ir siempre a la calle pendiente más cercana (equivale a no planificar)",
    "DCPP": "Recorrido óptimo que pasa por todas las calles con el menor trayecto",
    "CARP+Tabú": "Divide el recorrido en viajes de 30 km y lo mejora por prueba y error",
}

# Paleta validada con dataviz/validate_palette.js: neutros + un acento ámbar para lo crítico
PRIMARIO = "#4A6578"
PRIMARIO_SUAVE = "#9DB0BE"
NEUTRO_SUAVE = "#E3E8ED"
TEXTO = "#1F2A33"
TEXTO_SUAVE = "#5E6B78"
ACENTO = "#D98E04"
# Escala secuencial (un tono, claro -> oscuro) validada con validate_palette.js --ordinal
ESCALA_AHORRO = ["#9DB0BE", "#7D93A5", "#5F7A8D", "#4A6578", "#2C3E4C"]

CSS = f"""
<style>
.block-container {{padding-top: 2rem; max-width: 1400px;}}
.titular {{font-size: 2rem; font-weight: 700; color: {TEXTO}; line-height: 1.2; margin: 0;}}
.bajada {{color: {TEXTO_SUAVE}; font-size: 1.05rem; margin: .4rem 0 1.3rem;}}
.bajada b {{color: {TEXTO}; font-weight: 600;}}
.kpi {{border: 1px solid {NEUTRO_SUAVE}; border-radius: 10px; padding: 14px 16px; min-height: 196px;}}
.kpi.principal {{background: {PRIMARIO}; border-color: {PRIMARIO};}}
.kpi.principal .valor, .kpi.principal .comp {{color: #FFFFFF;}}
.kpi.principal .label, .kpi.principal .meta {{color: #DCE4EA;}}
.kpi.alerta {{border-left: 5px solid {ACENTO};}}
.kpi .label {{color: {TEXTO_SUAVE}; font-size: .9rem;}}
.kpi .valor {{color: {TEXTO}; font-size: 2.2rem; font-weight: 700; line-height: 1.15; margin: 2px 0 4px;}}
.kpi.principal .valor {{font-size: 3rem;}}
.kpi .comp {{color: {TEXTO}; font-size: .92rem;}}
.kpi .meta {{color: {TEXTO_SUAVE}; font-size: .84rem; margin-top: 3px;}}
.kpi .meta.alerta {{color: {ACENTO}; font-weight: 600;}}
.seccion {{font-size: 1.2rem; font-weight: 700; color: {TEXTO}; margin: 0 0 .15rem;}}
.nota {{color: {TEXTO_SUAVE}; font-size: .85rem; margin: 0 0 .4rem;}}
.sw {{display: inline-block; width: .7em; height: .7em; border-radius: 2px; margin: 0 .25em 0 .6em;
      vertical-align: baseline;}}
</style>
"""


def _rgb(hex_color, alpha=255):
    h = hex_color.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)] + [alpha]


def _sw(color):
    return f'<span class="sw" style="background:{color}"></span>'


SECTOR_LABELS = {}


def zona(s):
    return SECTOR_LABELS.get(s, f"Ruta {s + 1:02d}")


def _y(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " y " + items[-1]


def zonas(ss):
    ss = list(ss)
    return zona(ss[0]) if len(ss) == 1 else _y(zona(s) for s in ss)


def soles(x):
    if abs(x) >= 1e6:
        return f"S/ {x / 1e6:.1f} millones"
    if abs(x) >= 1e4:
        return f"S/ {x / 1e3:,.0f} mil"
    return f"S/ {x:,.0f}"


def miles(x):
    return f"{x:,.0f}"


@st.cache_data
def load_data(path, _mtime):
    sheets = pd.read_excel(path, sheet_name=None, dtype=ID_COLS)
    calles = sheets["calles"]
    calles["path"] = [[list(c) for c in wkt_loads(w).coords] for w in calles["geometria_wkt"]]
    return sheets


def route_geometry(ruta, calles):
    """Geometría de la ruta sobre las calles reales y conteo de pasadas por tramo."""
    geom, info = {}, {}
    for u, v, p, nom, lon in zip(calles["nodo_origen"], calles["nodo_destino"], calles["path"],
                                 calles["nombre"], calles["longitud_m"]):
        geom.setdefault((u, v), p)
        geom.setdefault((v, u), p[::-1])
        info.setdefault(frozenset((u, v)), (nom, lon))
    ruta = ruta.sort_values("paso")
    nodos = list(ruta["nodo_id"])
    coords = dict(zip(ruta["nodo_id"], zip(ruta["lon"], ruta["lat"])))
    path = [list(coords[nodos[0]])] if nodos else []
    tramos = {}
    for a, b in zip(nodos, nodos[1:]):
        seg = geom.get((a, b), [list(coords[a]), list(coords[b])])
        path.extend(seg[1:])
        tramos.setdefault(frozenset((a, b)), seg)
    pasadas = Counter(frozenset(p) for p in zip(nodos, nodos[1:]))
    return path, tramos, pasadas, info


def _kpi(label, valor, comp, meta, tipo="", meta_alerta=False):
    meta_cls = "meta alerta" if meta_alerta else "meta"
    return (f'<div class="kpi {tipo}"><div class="label">{label}</div><div class="valor">{valor}</div>'
            f'<div class="comp">{comp}</div><div class="{meta_cls}">{meta}</div></div>')


def _limpio(chart, height):
    return (chart.properties(height=height)
            .configure_view(strokeWidth=0)
            .configure_axis(grid=False, domain=False, ticks=False, labelColor=TEXTO,
                            titleColor=TEXTO_SUAVE, labelFontSize=13)
            .configure_text(font="sans-serif"))


def mapa_ahorro(df, calles, nodos):
    """Calles de cada zona coloreadas por su ahorro (más oscuro = más ahorro) con etiquetas."""
    orden = df.sort_values("ahorro_anual")["sector"].tolist()   # de menor a mayor ahorro
    paso = {s: ESCALA_AHORRO[round(i * (len(ESCALA_AHORRO) - 1) / max(len(orden) - 1, 1))]
            for i, s in enumerate(orden)}
    por_sector = df.set_index("sector")
    c = calles[["path", "sector", "nombre"]].copy()
    c["color"] = [_rgb(paso[s]) if s in paso else _rgb(NEUTRO_SUAVE) for s in c["sector"]]
    c["zona"] = [zona(s) if s in paso else "Acceso al depósito" for s in c["sector"]]
    c["ahorro"] = [f"Ahorro: {soles(por_sector.loc[s, 'ahorro_anual'])} al año" if s in paso else ""
                   for s in c["sector"]]
    c["ancho"] = [5 if s == orden[-1] else 2.5 for s in c["sector"]]   # resalta la zona del titular
    # Etiqueta sobre el punto de calle de la zona más cercano a su centro (no en un vacío)
    centros = []
    for s in orden:
        pts = [pt for path in c.loc[c["sector"] == s, "path"] for pt in path]
        cx = sum(pt[0] for pt in pts) / len(pts)
        cy = sum(pt[1] for pt in pts) / len(pts)
        lon, lat = min(pts, key=lambda pt: (pt[0] - cx) ** 2 + (pt[1] - cy) ** 2)
        centros.append({"sector": s, "lon": lon, "lat": lat})
    centros = pd.DataFrame(centros).set_index("sector").join(por_sector[["zona", "ahorro_anual"]]).reset_index()
    centros["texto"] = [f"{z}\n{soles(a)}" for z, a in zip(centros["zona"], centros["ahorro_anual"])]
    layers = [
        pdk.Layer("PathLayer", c, get_path="path", get_color="color", get_width="ancho",
                  width_units='"pixels"', pickable=True),
        pdk.Layer("ScatterplotLayer", nodos[nodos["es_deposito"] == "Sí"], get_position=["lon", "lat"],
                  get_fill_color=_rgb(TEXTO), get_line_color=[255, 255, 255], stroked=True,
                  line_width_min_pixels=2, radius_min_pixels=6),
        pdk.Layer("TextLayer", centros, get_position=["lon", "lat"], get_text="texto", get_size=14,
                  get_color=_rgb(TEXTO), font_weight=700, get_text_anchor='"middle"',
                  font_family='"Helvetica, Arial, sans-serif"',
                  get_alignment_baseline='"center"', background=True,
                  get_background_color=[255, 255, 255, 225], background_padding=[6, 3, 6, 3]),
    ]
    puntos = [pt for path in c.loc[c["sector"].isin(paso), "path"] for pt in path]
    vista = pdk.data_utils.compute_view(puntos, 1)
    vista.zoom -= 0.4   # margen para que las zonas periféricas no queden cortadas
    return pdk.Deck(layers=layers, initial_view_state=vista,
                    map_style="light", tooltip={"text": "{zona}\n{ahorro}\n{nombre}"})


def chart_ahorro(df):
    """Ahorro anual por zona (una sola serie, ordenada de mayor a menor)."""
    df = df.sort_values("ahorro_anual", ascending=False)
    y = alt.Y("zona:N", title=None, sort=list(df["zona"]))
    tooltip = [alt.Tooltip("zona:N", title="Zona"),
               alt.Tooltip("ahorro_anual:Q", format=",.0f", title="Ahorro al año (S/)"),
               alt.Tooltip("ahorro_km:Q", format=".1f", title="km menos por vuelta"),
               alt.Tooltip("ahorro_pct:Q", format=".0f", title="% menos de recorrido")]
    barras = alt.Chart(df).mark_bar(height=18, cornerRadiusEnd=4, color=PRIMARIO).encode(
        y=y, x=alt.X("ahorro_anual:Q", title=None, axis=None,
                     scale=alt.Scale(domain=[0, df["ahorro_anual"].max() * 1.8])),
        tooltip=tooltip)
    texto = alt.Chart(df).mark_text(align="left", dx=8, fontSize=13, color=TEXTO).encode(
        y=y, x="ahorro_anual:Q", text="etiqueta:N", tooltip=tooltip)
    return _limpio(barras + texto, 34 * len(df) + 10)


def chart_turno(df):
    """Horas de recorrido por zona con la ruta planificada frente al turno de trabajo."""
    df = df.sort_values("horas_plan", ascending=False)
    y = alt.Y("zona:N", title=None, sort=list(df["zona"]))
    tooltip = [alt.Tooltip("zona:N", title="Zona"),
               alt.Tooltip("horas_plan:Q", format=".1f", title="Horas (planificada)"),
               alt.Tooltip("horas_ref:Q", format=".1f", title="Horas (sin planificar)")]
    barras = alt.Chart(df).mark_bar(height=24, cornerRadiusEnd=4).encode(
        y=y, x=alt.X("horas_plan:Q", title=None, axis=None,
                     scale=alt.Scale(domain=[0, max(df["horas_plan"].max(), TURNO_H) * 1.3])),
        color=alt.condition(alt.datum.horas_plan > TURNO_H, alt.value(ACENTO), alt.value(PRIMARIO_SUAVE)),
        tooltip=tooltip)
    texto = alt.Chart(df).mark_text(align="left", dx=6, fontSize=13, color=TEXTO).encode(
        y=y, x="horas_plan:Q", text=alt.Text("horas_plan:Q", format=".1f"))
    regla = alt.Chart(pd.DataFrame({"h": [TURNO_H]})).mark_rule(color=TEXTO_SUAVE, strokeDash=[4, 3]).encode(x="h:Q")
    regla_txt = alt.Chart(pd.DataFrame({"h": [TURNO_H], "t": [f"turno de {TURNO_H} h"]})).mark_text(
        align="left", dx=4, dy=-8, fontSize=12, color=TEXTO_SUAVE).encode(x="h:Q", y=alt.value(0), text="t:N")
    return _limpio(barras + texto + regla + regla_txt, 58 * len(df) + 20)


def main():
    st.set_page_config(page_title="Recolección Chachapoyas", page_icon="🚛", layout="wide")
    st.markdown(CSS, unsafe_allow_html=True)

    if not os.path.exists(EXCEL_FILE):
        st.error("No se encontró el Excel de resultados. Genéralo con "
                 "`uv run python src/exportar_powerbi.py` y recarga la página.")
        st.stop()
    d = load_data(EXCEL_FILE, os.path.getmtime(EXCEL_FILE))
    res, calles, nodos, rutas = d["resultados"], d["calles"], d["nodos"], d["rutas"]
    SECTOR_LABELS.clear()
    for _, row in d["sectores"].iterrows():
        sec_id = int(row["sector"])
        if sec_id >= 0:
            SECTOR_LABELS[sec_id] = str(row["nombre_sector"])
    info = dict(zip(d["info"]["parametro"], d["info"]["valor"]))
    algos = list(d["algoritmos"].sort_values("orden")["algoritmo"])
    sectores = sorted(res["sector"].unique())

    # La ruta planificada es el método con menor distancia total
    totales = res.groupby("algoritmo")["distancia_total_km"].sum()
    plan = totales.drop(REFERENCIA, errors="ignore").idxmin()

    # ── Supuestos de costo (barra lateral, editables y con restablecer) ──
    for k, v in COSTOS_DEFECTO.items():
        st.session_state.setdefault(k, v)

    def _reset():
        for k, v in COSTOS_DEFECTO.items():
            st.session_state[k] = v

    with st.sidebar:
        st.markdown("### Supuestos de costo")
        st.caption("Valores de referencia. Reemplácelos con los costos reales de la municipalidad; "
                   "todas las cifras en soles se recalculan.")
        st.number_input("Costo por km recorrido (S/)", min_value=0.0, step=0.10, format="%.2f", key="costo_km",
                        help="Combustible y mantenimiento del camión recolector por kilómetro.")
        st.number_input("Costo por hora de cuadrilla (S/)", min_value=0.0, step=5.0, format="%.2f",
                        key="costo_hora", help="Chofer y ayudantes durante una hora de recorrido.")
        st.number_input("Vueltas a la ciudad por semana", min_value=1, max_value=7, step=1, key="dias_semana",
                        help="Cuántas veces por semana se recorren las 5 zonas.")
        st.button("Restablecer valores", on_click=_reset, width="stretch")
        st.divider()
        st.caption(f"Velocidad media del camión: {info.get('velocidad_kmh')} km/h (dato del estudio). "
                   f"Turno de referencia: {TURNO_H} h.")

    costo_km, costo_hora = st.session_state["costo_km"], st.session_state["costo_hora"]
    vueltas_anio = st.session_state["dias_semana"] * 52

    # ── Cifras: ruta planificada frente a ruta sin planificar ──
    p = res[res["algoritmo"] == plan].set_index("sector").loc[sectores]
    b = res[res["algoritmo"] == REFERENCIA].set_index("sector").loc[sectores]
    km_p, km_b = p["distancia_total_km"].sum(), b["distancia_total_km"].sum()
    h_p, h_b = p["tiempo_estimado_h"].sum(), b["tiempo_estimado_h"].sum()
    calle_km = p["distancia_servida_km"].sum()
    ahorro_km, ahorro_h = km_b - km_p, h_b - h_p
    ahorro_vuelta_comb = ahorro_km * costo_km
    ahorro_vuelta_cuad = ahorro_h * costo_hora
    ahorro_anual = (ahorro_vuelta_comb + ahorro_vuelta_cuad) * vueltas_anio
    pct_km = ahorro_km / km_b * 100
    exc_p = [s for s in sectores if p.loc[s, "tiempo_estimado_h"] > TURNO_H]
    exc_b = [s for s in sectores if b.loc[s, "tiempo_estimado_h"] > TURNO_H]

    # ── Nivel 1 · Resumen: titular de 5 segundos + KPIs ──
    st.markdown(
        f'<div class="titular">Planificar las rutas de recolección ahorraría {soles(ahorro_anual)} al año</div>'
        f'<div class="bajada">Los camiones recorrerían <b>{pct_km:.0f} % menos</b> para limpiar las mismas calles '
        f'que con una ruta sin planificar. Estimado con los costos de la barra lateral.</div>', unsafe_allow_html=True)

    k1, k2, k3, k4 = st.columns([1.35, 1, 1, 1])
    k1.markdown(_kpi("Ahorro estimado al año", soles(ahorro_anual),
                     f"{soles((ahorro_vuelta_comb + ahorro_vuelta_cuad))} menos en cada vuelta a la ciudad",
                     f"Combustible y mantenimiento: {soles(ahorro_vuelta_comb * vueltas_anio)} · "
                     f"Horas de cuadrilla: {soles(ahorro_vuelta_cuad * vueltas_anio)}", "principal"),
                unsafe_allow_html=True)
    k2.markdown(_kpi("Kilómetros menos al año", f"{miles(ahorro_km * vueltas_anio)} km",
                     f"▼ {ahorro_km:.0f} km en cada vuelta",
                     f"Por cada 10 km de calle: {10 * km_p / calle_km:.1f} km de recorrido "
                     f"(sin planificar, {10 * km_b / calle_km:.1f})"), unsafe_allow_html=True)
    k3.markdown(_kpi("Horas liberadas al año", f"{miles(ahorro_h * vueltas_anio)} h",
                     f"▼ {ahorro_h:.1f} h en cada vuelta",
                     f"{ahorro_h * vueltas_anio / TURNO_H:,.0f} turnos de {TURNO_H} h para otras tareas"),
                unsafe_allow_html=True)
    k4.markdown(_kpi(f"Zonas que exceden {TURNO_H} h", f"{len(exc_p)} de {len(sectores)}",
                     f"Sin planificar: {len(exc_b)} de {len(sectores)}",
                     (f"{zonas(exc_p)} necesita{'n' if len(exc_p) > 1 else ''} refuerzo"
                      if exc_p else "Todas las zonas se completan en un turno"),
                     "alerta" if exc_p else "", meta_alerta=bool(exc_p)), unsafe_allow_html=True)

    st.write("")

    # ── Nivel 2 · Contexto: dónde se ahorra (centro) y dónde actuar (derecha) ──
    df = pd.DataFrame({
        "sector": sectores, "zona": [zona(s) for s in sectores],
        "ahorro_km": (b["distancia_total_km"] - p["distancia_total_km"]).values,
        "ahorro_h": (b["tiempo_estimado_h"] - p["tiempo_estimado_h"]).values,
        "ahorro_pct": ((1 - p["distancia_total_km"] / b["distancia_total_km"]) * 100).values,
        "horas_plan": p["tiempo_estimado_h"].values, "horas_ref": b["tiempo_estimado_h"].values,
    })
    df["ahorro_anual"] = (df["ahorro_km"] * costo_km + df["ahorro_h"] * costo_hora) * vueltas_anio
    df["etiqueta"] = [f"{soles(a)} · {pct:.0f} % menos recorrido"
                      for a, pct in zip(df["ahorro_anual"], df["ahorro_pct"])]
    top = df.loc[df["ahorro_anual"].idxmax()]

    c_centro, c_der = st.columns([3, 2], gap="large")
    with c_centro:
        st.markdown(f'<div class="seccion">En la {top["zona"]} el recorrido se reduce a la mitad</div>'
                    if top["ahorro_pct"] >= 45 else
                    f'<div class="seccion">La {top["zona"]} es donde más se ahorra</div>',
                    unsafe_allow_html=True)
        st.markdown(f'<div class="nota">Ahorro estimado al año en cada zona. Todas las zonas ahorran; '
                    f'la {top["zona"]} aporta {soles(top["ahorro_anual"])}. Más oscuro = más ahorro'
                    f'{_sw(TEXTO)}depósito</div>', unsafe_allow_html=True)
        st.pydeck_chart(mapa_ahorro(df, calles, nodos), height=380)
        st.altair_chart(chart_ahorro(df), width="stretch")
    with c_der:
        if exc_p:
            msg = f"{zonas(exc_p)} necesita{'n' if len(exc_p) > 1 else ''} más de un turno"
            nota = (f"Aun con rutas planificadas superan las {TURNO_H} h. Opciones: dividir la zona, "
                    f"sumar un camión o un segundo turno.")
        else:
            msg = f"Todas las zonas se completan en un turno de {TURNO_H} h"
            nota = "Con rutas planificadas no hacen falta turnos adicionales."
        st.markdown(f'<div class="seccion">{msg}</div><div class="nota">{nota}'
                    f'{_sw(ACENTO)}supera el turno</div>', unsafe_allow_html=True)
        st.altair_chart(chart_turno(df), width="stretch")

    # ── Nivel 3 · Respaldo técnico de la investigación (a un clic) ──
    st.divider()
    with st.expander("Respaldo técnico: cómo se obtuvieron estas cifras", expanded=False):
        st.markdown(
            f'<div class="nota">El estudio comparó {len(algos)} métodos para trazar las rutas sobre el mapa vial '
            f'de Chachapoyas ({calle_km:.1f} km de calles a atender, divididas en {len(sectores)} zonas). '
            f'La <b>ruta planificada</b> es el método con menor recorrido ({plan}); la <b>ruta sin '
            f'planificar</b> es el método {REFERENCIA}, que va siempre a la calle pendiente más cercana. '
            f'Tiempos calculados a {info.get("velocidad_kmh")} km/h. Datos del {info.get("fecha_generacion", "—")}.'
            f'</div>', unsafe_allow_html=True)

        t_met, t_mapa, t_tabla = st.tabs(["Comparación de métodos", "Mapa de la ruta planificada",
                                          "Resultados por zona"])
        with t_met:
            comp = res.groupby("algoritmo")[["distancia_total_km", "tiempo_estimado_h"]].sum().reindex(algos)
            comp["km_por_10"] = 10 * comp["distancia_total_km"] / calle_km
            comp["zonas_ganadas"] = res[res["mejor_del_sector"] == "Sí"].groupby("algoritmo").size()
            comp = comp.fillna({"zonas_ganadas": 0}).reset_index()
            comp["Método"] = comp["algoritmo"]
            comp["Cómo trabaja"] = comp["algoritmo"].map(DESCRIPCION_METODO).fillna("—")
            st.dataframe(comp[["Método", "Cómo trabaja", "distancia_total_km", "tiempo_estimado_h",
                               "km_por_10", "zonas_ganadas"]],
                         hide_index=True, width="stretch",
                         column_config={
                             "distancia_total_km": st.column_config.NumberColumn("km por vuelta", format="%.1f"),
                             "tiempo_estimado_h": st.column_config.NumberColumn("Horas por vuelta", format="%.1f"),
                             "km_por_10": st.column_config.NumberColumn("km recorridos por 10 km de calle",
                                                                        format="%.1f"),
                             "zonas_ganadas": st.column_config.NumberColumn("Zonas donde es el mejor",
                                                                            format="%d")})

        with t_mapa:
            sector_det = st.selectbox("Zona", sectores, format_func=zona,
                                      index=sectores.index(exc_p[0]) if exc_p else 0)
            ruta = rutas[(rutas["algoritmo"] == plan) & (rutas["sector"] == sector_det)]
            path, tramos, pasadas, info_tramo = route_geometry(ruta, calles)
            repetidos = sorted(((n, par) for par, n in pasadas.items() if n >= PASADAS_ALERTA),
                               key=lambda x: -x[0])
            en_zona = calles["sector"] == sector_det
            layers = [
                pdk.Layer("PathLayer", calles[~en_zona], get_path="path", get_color=_rgb(NEUTRO_SUAVE),
                          width_min_pixels=1.5, pickable=True),
                pdk.Layer("PathLayer", calles[en_zona], get_path="path", get_color=_rgb(PRIMARIO_SUAVE),
                          width_min_pixels=2.5, pickable=True),
                pdk.Layer("PathLayer", [{"path": path}], get_path="path", get_color=_rgb(PRIMARIO),
                          width_min_pixels=3.5),
                pdk.Layer("PathLayer", [{"path": tramos[par]} for _, par in repetidos],
                          get_path="path", get_color=_rgb(ACENTO), width_min_pixels=6),
                pdk.Layer("ScatterplotLayer", nodos[nodos["es_deposito"] == "Sí"], get_position=["lon", "lat"],
                          get_fill_color=_rgb(TEXTO), get_line_color=[255, 255, 255], stroked=True,
                          line_width_min_pixels=2, radius_min_pixels=7),
            ]
            f = p.loc[sector_det]
            st.markdown(f'<div class="nota">{zona(sector_det)}: {f["distancia_total_km"]:.1f} km por vuelta, '
                        f'{f["tiempo_estimado_h"]:.1f} h.{_sw(PRIMARIO)}ruta planificada'
                        f'{_sw(ACENTO)}calle que se recorre {PASADAS_ALERTA} o más veces{_sw(TEXTO)}depósito</div>',
                        unsafe_allow_html=True)
            st.pydeck_chart(pdk.Deck(layers=layers, initial_view_state=pdk.data_utils.compute_view(path, 1),
                                     map_style="light", tooltip={"text": "{nombre}\n{longitud_m} m"}),
                            height=500)
            if repetidos:
                st.dataframe(pd.DataFrame([{"Veces que se recorre": n,
                                            "Calle": info_tramo.get(par, ("—", None))[0],
                                            "Longitud (m)": info_tramo.get(par, (None, None))[1]}
                                           for n, par in repetidos]),
                             hide_index=True, width="stretch")

        with t_tabla:
            tabla = df.assign(km_plan=p["distancia_total_km"].values, km_ref=b["distancia_total_km"].values)
            st.dataframe(tabla[["zona", "km_ref", "km_plan", "ahorro_km", "horas_ref", "horas_plan",
                                "ahorro_anual"]],
                         hide_index=True, width="stretch",
                         column_config={
                             "zona": "Zona",
                             "km_ref": st.column_config.NumberColumn("km sin planificar", format="%.1f"),
                             "km_plan": st.column_config.NumberColumn("km planificada", format="%.1f"),
                             "ahorro_km": st.column_config.NumberColumn("km menos", format="%.1f"),
                             "horas_ref": st.column_config.NumberColumn("Horas sin planificar", format="%.1f"),
                             "horas_plan": st.column_config.NumberColumn("Horas planificada", format="%.1f"),
                             "ahorro_anual": st.column_config.NumberColumn("Ahorro al año (S/)", format="%.0f")})
            with open(EXCEL_FILE, "rb") as fh:
                st.download_button("Descargar todos los datos (Excel)", fh, file_name="rutas_chachapoyas.xlsx")


if __name__ == "__main__":
    main()
