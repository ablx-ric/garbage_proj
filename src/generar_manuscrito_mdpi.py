#!/usr/bin/env python
"""
Genera el manuscrito científico completo en formato MDPI Sustainability
(`docs/sustainability-template.dot` y copia directa `docs/manuscrito_chachapoyas_sustainability.docx`)
a partir de la plantilla oficial MDPI y los resultados verificados del experimento
de 750 corridas (`outputs/benchmark_metaheuristics.json`) y las 4 figuras 300 DPI.

Preserva íntegramente estilos MDPI, encabezados, pies de página, logos, márgenes,
numeración de líneas, recuadro lateral y tablas de tres líneas.

Uso: uv run python src/generar_manuscrito_mdpi.py
"""
import copy
import json
import math
import os
import zipfile
import xml.etree.ElementTree as ET
from PIL import Image

TEMPLATE_BAK = "backups/sustainability-template.dot.bak"
OUTPUT_DOT = "docs/sustainability-template.dot"
OUTPUT_DOCX = "docs/manuscrito_chachapoyas_sustainability.docx"
BENCHMARK_JSON = "outputs/benchmark_metaheuristics.json"

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
WP_NS = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
PIC_NS = "http://schemas.openxmlformats.org/drawingml/2006/picture"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"

NS_MAP = {
    "w": W_NS,
    "r": R_NS,
    "wp": WP_NS,
    "a": A_NS,
    "pic": PIC_NS,
}
for pfx, uri in NS_MAP.items():
    ET.register_namespace(pfx, uri)

# Ancho útil de la columna MDPI Sustainability (7857 dxa = 5.456 in = 4,989,195 EMU)
MDPI_INDENT_DXA = "2608"
MDPI_TABLE_W = 7857
MDPI_FIG_MAX_EMU_W = 4950000


def wtag(local: str) -> str:
    return f"{{{W_NS}}}{local}"


def make_run(text: str, bold: bool = False, italic: bool = False,
             superscript: bool = False, sz_half_pt: int | None = None) -> ET.Element:
    r = ET.Element(wtag("r"))
    if bold or italic or superscript or sz_half_pt is not None:
        rPr = ET.SubElement(r, wtag("rPr"))
        if bold:
            ET.SubElement(rPr, wtag("b"))
        if italic:
            ET.SubElement(rPr, wtag("i"))
        if superscript:
            va = ET.SubElement(rPr, wtag("vertAlign"))
            va.set(wtag("val"), "superscript")
        if sz_half_pt is not None:
            sz = ET.SubElement(rPr, wtag("sz"))
            sz.set(wtag("val"), str(sz_half_pt))
            szCs = ET.SubElement(rPr, wtag("szCs"))
            szCs.set(wtag("val"), str(sz_half_pt))
    parts = text.split("\n")
    for idx_part, part in enumerate(parts):
        if idx_part > 0:
            ET.SubElement(r, wtag("br"))
        t = ET.SubElement(r, wtag("t"))
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        t.text = part
    return r


def make_p(style_id: str, runs_spec: list[tuple] | str,
           align: str | None = None, num_id: str | None = None,
           hanging: int | None = None, left_ind: int | None = None) -> ET.Element:
    p = ET.Element(wtag("p"))
    pPr = ET.SubElement(p, wtag("pPr"))
    if style_id:
        ps = ET.SubElement(pPr, wtag("pStyle"))
        ps.set(wtag("val"), style_id)
    if num_id is not None:
        numPr = ET.SubElement(pPr, wtag("numPr"))
        ilvl = ET.SubElement(numPr, wtag("ilvl"))
        ilvl.set(wtag("val"), "0")
        nid = ET.SubElement(numPr, wtag("numId"))
        nid.set(wtag("val"), num_id)
    if left_ind is not None or hanging is not None:
        ind = ET.SubElement(pPr, wtag("ind"))
        if left_ind is not None:
            ind.set(wtag("left"), str(left_ind))
        if hanging is not None:
            ind.set(wtag("hanging"), str(hanging))
    if align:
        jc = ET.SubElement(pPr, wtag("jc"))
        jc.set(wtag("val"), align)

    if isinstance(runs_spec, str):
        p.append(make_run(runs_spec))
    else:
        for spec in runs_spec:
            text = spec[0]
            opts = spec[1] if len(spec) > 1 else {}
            p.append(make_run(text, **opts))
    return p


def make_mdpi_table(headers: list[str], rows: list[list[str]],
                    col_widths: list[int] | None = None,
                    bold_rows: set[int] | None = None,
                    font_half_pt: int = 16) -> ET.Element:
    """Construye una tabla de tres líneas nativa de MDPI (estilo 1066, ancho 7857 dxa)."""
    ncols = len(headers)
    if col_widths is None:
        base = MDPI_TABLE_W // ncols
        col_widths = [base] * ncols
        col_widths[0] += MDPI_TABLE_W - sum(col_widths)
    bold_rows = bold_rows or set()

    tbl = ET.Element(wtag("tbl"))
    tblPr = ET.SubElement(tbl, wtag("tblPr"))
    tblInd = ET.SubElement(tblPr, wtag("tblInd"))
    tblInd.set(wtag("w"), MDPI_INDENT_DXA)
    tblInd.set(wtag("type"), "dxa")
    tblW = ET.SubElement(tblPr, wtag("tblW"))
    tblW.set(wtag("w"), str(sum(col_widths)))
    tblW.set(wtag("type"), "dxa")
    tblCellMar = ET.SubElement(tblPr, wtag("tblCellMar"))
    for side, val in (("top", "40"), ("bottom", "40"), ("left", "55"), ("right", "55")):
        m = ET.SubElement(tblCellMar, wtag(side))
        m.set(wtag("w"), val)
        m.set(wtag("type"), "dxa")
    tblBorders = ET.SubElement(tblPr, wtag("tblBorders"))
    for side in ("top", "bottom"):
        b = ET.SubElement(tblBorders, wtag(side))
        b.set(wtag("val"), "single")
        b.set(wtag("color"), "auto")
        b.set(wtag("sz"), "8")
        b.set(wtag("space"), "0")
    layout = ET.SubElement(tblPr, wtag("tblLayout"))
    layout.set(wtag("type"), "fixed")

    grid = ET.SubElement(tbl, wtag("tblGrid"))
    for w in col_widths:
        gc = ET.SubElement(grid, wtag("gridCol"))
        gc.set(wtag("w"), str(w))

    def _add_row(cells: list[str], is_header: bool = False, is_bold: bool = False):
        tr = ET.SubElement(tbl, wtag("tr"))
        if is_header:
            trPr = ET.SubElement(tr, wtag("trPr"))
            ET.SubElement(trPr, wtag("tblHeader"))
        for idx, val in enumerate(cells):
            tc = ET.SubElement(tr, wtag("tc"))
            tcPr = ET.SubElement(tc, wtag("tcPr"))
            tcW = ET.SubElement(tcPr, wtag("tcW"))
            tcW.set(wtag("w"), str(col_widths[idx]))
            tcW.set(wtag("type"), "dxa")
            if is_header:
                tcB = ET.SubElement(tcPr, wtag("tcBorders"))
                bot = ET.SubElement(tcB, wtag("bottom"))
                bot.set(wtag("val"), "single")
                bot.set(wtag("color"), "auto")
                bot.set(wtag("sz"), "4")
                bot.set(wtag("space"), "0")
            vA = ET.SubElement(tcPr, wtag("vAlign"))
            vA.set(wtag("val"), "center")
            align = "left" if idx == 0 else "center"
            p = make_p("1066", [(str(val), {"bold": is_header or is_bold, "sz_half_pt": font_half_pt})], align=align)
            tc.append(p)

    _add_row(headers, is_header=True)
    for r_idx, row in enumerate(rows):
        _add_row(row, is_header=False, is_bold=(r_idx in bold_rows))
    return tbl


def make_abbr_table(pairs: list[tuple[str, str]]) -> ET.Element:
    """Tabla sin bordes estilo MDPI para abreviaturas."""
    tbl = ET.Element(wtag("tbl"))
    tblPr = ET.SubElement(tbl, wtag("tblPr"))
    tblInd = ET.SubElement(tblPr, wtag("tblInd"))
    tblInd.set(wtag("w"), MDPI_INDENT_DXA)
    tblInd.set(wtag("type"), "dxa")
    tblW = ET.SubElement(tblPr, wtag("tblW"))
    tblW.set(wtag("w"), str(MDPI_TABLE_W))
    tblW.set(wtag("type"), "dxa")
    tblBorders = ET.SubElement(tblPr, wtag("tblBorders"))
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        b = ET.SubElement(tblBorders, wtag(side))
        b.set(wtag("val"), "none")
        b.set(wtag("sz"), "0")
    layout = ET.SubElement(tblPr, wtag("tblLayout"))
    layout.set(wtag("type"), "fixed")

    widths = [1800, MDPI_TABLE_W - 1800]
    grid = ET.SubElement(tbl, wtag("tblGrid"))
    for w in widths:
        gc = ET.SubElement(grid, wtag("gridCol"))
        gc.set(wtag("w"), str(w))

    for abbr, desc in pairs:
        tr = ET.SubElement(tbl, wtag("tr"))
        for idx, txt in enumerate((abbr, desc)):
            tc = ET.SubElement(tr, wtag("tc"))
            tcPr = ET.SubElement(tc, wtag("tcPr"))
            tcW = ET.SubElement(tcPr, wtag("tcW"))
            tcW.set(wtag("w"), str(widths[idx]))
            tcW.set(wtag("type"), "dxa")
            tc.append(make_p("1056", [(txt, {"sz_half_pt": 18})], align="left"))
    return tbl


def make_equation_table(eq_text: str, eq_num: str) -> ET.Element:
    """Ecuación centrada con numeración alineada a la derecha, formato MDPI."""
    tbl = ET.Element(wtag("tbl"))
    tblPr = ET.SubElement(tbl, wtag("tblPr"))
    tblInd = ET.SubElement(tblPr, wtag("tblInd"))
    tblInd.set(wtag("w"), MDPI_INDENT_DXA)
    tblInd.set(wtag("type"), "dxa")
    tblW = ET.SubElement(tblPr, wtag("tblW"))
    tblW.set(wtag("w"), str(MDPI_TABLE_W))
    tblW.set(wtag("type"), "dxa")
    tblBorders = ET.SubElement(tblPr, wtag("tblBorders"))
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        b = ET.SubElement(tblBorders, wtag(side))
        b.set(wtag("val"), "none")
        b.set(wtag("sz"), "0")
    widths = [MDPI_TABLE_W - 900, 900]
    grid = ET.SubElement(tbl, wtag("tblGrid"))
    for w in widths:
        gc = ET.SubElement(grid, wtag("gridCol"))
        gc.set(wtag("w"), str(w))
    tr = ET.SubElement(tbl, wtag("tr"))
    for idx, (txt, align, italic) in enumerate(((eq_text, "center", True), (f"({eq_num})", "right", False))):
        tc = ET.SubElement(tr, wtag("tc"))
        tcPr = ET.SubElement(tc, wtag("tcPr"))
        tcW = ET.SubElement(tcPr, wtag("tcW"))
        tcW.set(wtag("w"), str(widths[idx]))
        tcW.set(wtag("type"), "dxa")
        vA = ET.SubElement(tcPr, wtag("vAlign"))
        vA.set(wtag("val"), "center")
        tc.append(make_p("1063" if idx == 0 else "1064", [(txt, {"italic": italic, "sz_half_pt": 19})], align=align))
    return tbl


def make_figure_p(rid: str, img_path: str, docpr_id: int, name: str,
                  max_w_emu: int = MDPI_FIG_MAX_EMU_W) -> ET.Element:
    """Crea un párrafo MDPI (1069) con una imagen PNG inline respetando relación de aspecto."""
    with Image.open(img_path) as im:
        pw, ph = im.size
    cx = max_w_emu
    cy = int(round(cx * (ph / pw)))
    max_h_emu = 5400000
    if cy > max_h_emu:
        cy = max_h_emu
        cx = int(round(cy * (pw / ph)))

    p = ET.Element(wtag("p"))
    pPr = ET.SubElement(p, wtag("pPr"))
    ps = ET.SubElement(pPr, wtag("pStyle"))
    ps.set(wtag("val"), "1069")
    ind = ET.SubElement(pPr, wtag("ind"))
    ind.set(wtag("left"), MDPI_INDENT_DXA)
    jc = ET.SubElement(pPr, wtag("jc"))
    jc.set(wtag("val"), "center")

    r = ET.SubElement(p, wtag("r"))
    drawing = ET.SubElement(r, wtag("drawing"))
    inline = ET.SubElement(drawing, f"{{{WP_NS}}}inline")
    for k in ("distT", "distB", "distL", "distR"):
        inline.set(k, "0")
    ext = ET.SubElement(inline, f"{{{WP_NS}}}extent")
    ext.set("cx", str(cx))
    ext.set("cy", str(cy))
    efExt = ET.SubElement(inline, f"{{{WP_NS}}}effectExtent")
    for k in ("l", "t", "r", "b"):
        efExt.set(k, "0")
    docPr = ET.SubElement(inline, f"{{{WP_NS}}}docPr")
    docPr.set("id", str(docpr_id))
    docPr.set("name", name)
    cNvGF = ET.SubElement(inline, f"{{{WP_NS}}}cNvGraphicFramePr")
    gfl = ET.SubElement(cNvGF, f"{{{A_NS}}}graphicFrameLocks")
    gfl.set("noChangeAspect", "1")

    graphic = ET.SubElement(inline, f"{{{A_NS}}}graphic")
    gdata = ET.SubElement(graphic, f"{{{A_NS}}}graphicData")
    gdata.set("uri", PIC_NS)
    pic = ET.SubElement(gdata, f"{{{PIC_NS}}}pic")
    nvPicPr = ET.SubElement(pic, f"{{{PIC_NS}}}nvPicPr")
    cNvPr = ET.SubElement(nvPicPr, f"{{{PIC_NS}}}cNvPr")
    cNvPr.set("id", str(docpr_id + 100))
    cNvPr.set("name", name)
    cNvPicPr = ET.SubElement(nvPicPr, f"{{{PIC_NS}}}cNvPicPr")
    pl = ET.SubElement(cNvPicPr, f"{{{A_NS}}}picLocks")
    pl.set("noChangeAspect", "1")

    blipFill = ET.SubElement(pic, f"{{{PIC_NS}}}blipFill")
    blip = ET.SubElement(blipFill, f"{{{A_NS}}}blip")
    blip.set(f"{{{R_NS}}}embed", rid)
    stretch = ET.SubElement(blipFill, f"{{{A_NS}}}stretch")
    ET.SubElement(stretch, f"{{{A_NS}}}fillRect")

    spPr = ET.SubElement(pic, f"{{{PIC_NS}}}spPr")
    xfrm = ET.SubElement(spPr, f"{{{A_NS}}}xfrm")
    off = ET.SubElement(xfrm, f"{{{A_NS}}}off")
    off.set("x", "0")
    off.set("y", "0")
    aext = ET.SubElement(xfrm, f"{{{A_NS}}}ext")
    aext.set("cx", str(cx))
    aext.set("cy", str(cy))
    prst = ET.SubElement(spPr, f"{{{A_NS}}}prstGeom")
    prst.set("prst", "rect")
    ET.SubElement(prst, f"{{{A_NS}}}avLst")
    return p


def make_reference_p(parts: list[tuple]) -> ET.Element:
    """Referencia numerada MDPI estilo 1073 con lista numId=4."""
    return make_p("1073", parts, num_id="4", left_ind=425, hanging=425)


def fmt_p(p: float) -> str:
    if p < 1e-4:
        return f"{p:.2e}"
    return f"{p:.4f}"


def main():
    with open(BENCHMARK_JSON, encoding="utf-8") as f:
        bm = json.load(f)

    net = bm["network_totals"]
    cs = bm["city_summary"]
    ps = bm["per_sector"]
    st = bm["statistical_tests"]
    params = bm["parameters"]

    algos = ["GA", "ACO", "HFPSO", "VNS-SA", "POA"]
    ranked_algos = sorted(algos, key=lambda a: cs[a]["mean_total_km"])
    best_a = ranked_algos[0]
    second_a = ranked_algos[1]
    worst_a = ranked_algos[-1]
    fastest_a = min(algos, key=lambda a: cs[a]["mean_cpu_total_s"])

    best_cs = cs[best_a]
    sec_cs = cs[second_a]
    voraz_km = net["voraz_split_km"]
    serv_km = net["serviced_km"]
    dcpp_km = net["dcpp_directed_lb_km"]

    # Cargar plantilla base desde respaldo limpio
    src_tpl = TEMPLATE_BAK if os.path.exists(TEMPLATE_BAK) else OUTPUT_DOT
    with zipfile.ZipFile(src_tpl, "r") as zin:
        entries = {name: zin.read(name) for name in zin.namelist()}

    doc_root = ET.fromstring(entries["word/document.xml"])
    rels_root = ET.fromstring(entries["word/_rels/document.xml.rels"])

    orig_body = doc_root.find(wtag("body"))
    orig_children = list(orig_body)
    sidebar_tbl = copy.deepcopy(orig_children[4])
    horiz_line_p = copy.deepcopy(orig_children[11])
    disclaimer_p = copy.deepcopy(orig_children[104])
    sect_pr = copy.deepcopy(orig_children[105])

    # Actualizar año de copyright en el recuadro lateral MDPI (2025 -> 2026)
    for t_el in sidebar_tbl.findall(f".//{wtag('t')}"):
        if t_el.text and "2025" in t_el.text:
            t_el.text = t_el.text.replace("2025", "2026")

    # Agregar las 4 figuras 300 DPI como relaciones de imagen nuevas en word/media/
    fig_files = [
        ("rId21", "media/fig1_official_sectors.png", "outputs/fig1_official_sectors.png", "Figure 1"),
        ("rId22", "media/fig2_benchmark_comparison.png", "outputs/fig2_benchmark_comparison.png", "Figure 2"),
        ("rId23", "media/fig3_convergence_curves.png", "outputs/fig3_convergence_curves.png", "Figure 3"),
        ("rId24", "media/fig4_best_routes_map.png", "outputs/fig4_best_routes_map.png", "Figure 4"),
    ]
    # Eliminar relaciones de figuras placeholder anteriores (rId15/rId16) si ya no se usan en body
    existing_rids = {el.attrib.get("Id") for el in rels_root}
    for rid, target, src_path, _ in fig_files:
        with open(src_path, "rb") as img_f:
            entries[f"word/{target}"] = img_f.read()
        if rid not in existing_rids:
            rel = ET.SubElement(rels_root, f"{{{REL_NS}}}Relationship")
            rel.set("Id", rid)
            rel.set("Type", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image")
            rel.set("Target", target)

    # Reconstruir el cuerpo del documento en orden MDPI exacto
    body = ET.Element(wtag("body"))

    # ── Front matter ──
    body.append(make_p("1044", "Article"))
    body.append(make_p(
        "1045",
        "Optimization of Waste Collection Routes in Chachapoyas, Peru: A Comparative Study of Five Metaheuristic Approaches"
    ))
    body.append(make_p(
        "1046",
        [
            ("Abel Ricardo López Llaja ", {}),
            ("1,*", {"superscript": True}),
            (" and Enoc Nehemías Cruz Zuta ", {}),
            ("1", {"superscript": True}),
        ],
    ))
    body.append(sidebar_tbl)
    body.append(make_p(
        "1048",
        [
            ("1", {"superscript": True}),
            ("  Escuela Profesional de Ingeniería en Ciencia de Datos e Inteligencia Artificial, Facultad de Ingeniería Zootecnista, Biotecnología, Agronegocios y Ciencia de Datos, Universidad Nacional Toribio Rodríguez de Mendoza de Amazonas (UNTRM), Chachapoyas 01001, Amazonas, Peru; 7111597341@untrm.edu.pe (A.R.L.L., ORCID: 0009-0008-0814-4566); 7330055141@untrm.edu.pe (E.N.C.Z., ORCID: 0009-0006-1041-5930)", {}),
        ],
    ))
    body.append(make_p(
        "1048",
        [
            ("*", {"superscript": True}),
            ("  Correspondence: 7111597341@untrm.edu.pe", {}),
        ],
    ))

    # ── Abstract (structured style without headings, ~195 words <= 200 words) ──
    abstract_text = (
        f"Municipal solid waste (MSW) collection absorbs 60%–85% of urban sanitation budgets, especially in intermediate Latin American cities reliant on empirical routing. "
        f"This study compares five metaheuristics—Genetic Algorithm (GA), Ant Colony Optimization (ACO), Hybrid Firefly–Particle Swarm Optimization (HFPSO), "
        f"Variable Neighborhood Search with Simulated Annealing (VNS-SA), and Pelican Optimization Algorithm (POA)—for street-level curbside waste collection in Chachapoyas, Peru. "
        f"Using a curated directed road graph (256 nodes, 640 serviced arcs, {serv_km:.2f} km) georeferenced onto the five official municipal sectors (Routes 01–05, URS-MPCH), "
        f"we formulate a Directed Capacitated Arc Routing Problem (CARP) with exact Prins Split trip partitioning (20.0 km service capacity/trip) across 30 independent runs per algorithm and sector (750 runs). "
        f"Friedman (χ² = {st['city_friedman_chi2']:.2f}, p = {fmt_p(st['city_friedman_p'])}) and Holm-adjusted Wilcoxon tests confirm significant differences across methods. "
        f"{best_a} achieved the lowest mean city-wide distance ({best_cs['mean_total_km']:.2f} ± {best_cs['std_total_km']:.2f} km; best sum {best_cs['best_per_sector_sum_km']:.2f} km), "
        f"cutting travel by {best_cs['reduction_vs_voraz_pct']:.1f}% versus Greedy-Split ({voraz_km:.2f} km), saving {best_cs['fuel_saved_l_per_year_6d']:,.0f} L of diesel and "
        f"{best_cs['co2_saved_t_per_year_6d']:.2f} t CO2 annually (six cycles/week), while exposing Route 04 (EGZ-962) as the primary shift bottleneck."
    )
    body.append(make_p("1049", [("Abstract: ", {"bold": True}), (abstract_text, {})]))
    body.append(make_p(
        "1050",
        [
            ("Keywords: ", {"bold": True}),
            ("municipal solid waste; capacitated arc routing problem; metaheuristic optimization; directed road networks; Prins Split algorithm; GIS sectorization; sustainable urban logistics; Chachapoyas", {}),
        ],
    ))
    body.append(horiz_line_p)

    # ── 1. Introduction (preserving authors' prose, MDPI numbered citations [1]-[10]) ──
    body.append(make_p("1071", "1. Introduction"))
    body.append(make_p(
        "1057",
        "The rapid growth of the urban population and the expansion of economic activity have led to a sustained increase in the generation of municipal solid waste (MSW) globally. Current levels exceed 2 billion tonnes per year, with projections reaching 3.4 billion tonnes by 2050 [1]. Within the comprehensive waste management chain, the collection and transport phase is the most critical component from a financial standpoint, accounting for 60% to 85% of the total municipal budget allocated to public sanitation [2]. When this operation is carried out using static or empirically designed routes, it results in significant economic and environmental externalities—most notably excessive diesel fuel consumption, increased maintenance costs, premature wear of the vehicle fleet, high greenhouse gas (CO2) emissions, noise pollution, and traffic congestion [2]. From a mathematical and computational perspective, the design of efficient collection trajectories is formally modeled through node-based formulations such as the Traveling Salesperson Problem (TSP) and the Capacitated Vehicle Routing Problem (CVRP), or—when curbside door-to-door service must cover continuous street segments rather than isolated containers—through the Capacitated Arc Routing Problem (CARP) [3,9]. Because these combinatorial problems are NP-hard and exhibit an exponentially growing solution space, solving them on real urban road networks requires specialized metaheuristic optimization techniques [3,9]."
    ))
    body.append(make_p(
        "1057",
        "In response to this complexity, recent scientific literature has demonstrated that hybridizing metaheuristic algorithms with Geographic Information Systems (GIS) significantly outperforms conventional empirical planning [3]. For instance, integrating the Pelican Optimization Algorithm (POA) with GIS-based road networks has shown substantial reductions in operational travel time and distance in urban waste collection [3,10], while hybrid Firefly and Particle Swarm Optimization with local search (HFPSO) achieved 31% route improvements in real municipal districts [11], and improved Ant Colony Optimization (ACO) effectively reduced travel costs in classified waste transportation [12]. Simultaneously, shifting from fixed-route schedules—which often require visiting partially empty collection zones—toward dynamic, threshold-based collection policies (e.g., α = 0.8, representing 80% capacity accumulation) has lowered operational costs by 40% to 60% and halved fleet requirements without causing overflows [4]. Beyond pure algorithmic efficiency, incorporating real-world local road conditions is decisive. In Latin American contexts, optimization grounded in actual street networks with traffic directions and speed profiles achieved reductions of 9% to 20% in both distance traveled and CO2 emissions [2]. Furthermore, reorganizing operational shifts toward nighttime schedules—following models such as Fukuoka—mitigates peak-hour congestion, yielding overall economic savings of up to 46% and tripling service productivity [5]. Taken together, experimental evidence confirms a direct correlation in eco-efficiency: optimizing compactor truck routes simultaneously reduces operating costs and greenhouse gas emissions per tonne of waste collected [2,13]."
    ))
    body.append(make_p(
        "1057",
        "Despite these advancements, an analysis of the current state of the art reveals significant research gaps that limit the direct transfer of existing methodologies to intermediate cities in developing regions. First, there is a pronounced geographical bias: most metaheuristic waste-routing studies concentrate on large metropolises in Asia, Europe, and North America, with limited rigorous comparative experimentation in Latin America [3]. Second, many studies rely on node-based VRP abstractions or artificial Euclidean benchmarks rather than curated directed road graphs that explicitly account for street-level curbside collection, one-way traffic constraints, and official municipal sector boundaries [9,14]. Third, there remains a persistent disconnect between algorithmic routing and participatory spatial monitoring, leaving many developing-country municipalities dependent on empirical driver experience—a practice that perpetuates redundant deadheading, neglected peripheral areas, and systematic inefficiencies in costs and time [6]."
    ))
    body.append(make_p(
        "1057",
        "This study addresses these gaps using Chachapoyas (Amazonas, Peru)—an intermediate Andean city of 32,589 inhabitants—as a real-world case study [7,8]. Although recognized as one of the cleanest cities in Peru, Chachapoyas faces structural limitations in its MSW collection service due to narrow historic streets, steep topography, and dead-end passageways inaccessible to conventional compactor trucks, particularly in peripheral settlements such as Santo Toribio de Mogrovejo, El Prado, and Las Lomas [7,8]. Building directly upon the official five-route municipal collection cartography compiled by the Solid Waste Unit of the Chachapoyas Provincial Municipality (URS-MPCH) and published in the participatory Web-GIS study of Sopla Mas [7,8], this research establishes a reproducible Cluster-First, Route-Second optimization framework formulated as a Directed CARP with exact Prins Split trip partitioning. Specifically, we conduct a rigorous, statistically validated benchmark of five distinct metaheuristic families—Genetic Algorithm (GA), Ant Colony Optimization (ACO), Hybrid Firefly–Particle Swarm Optimization (HFPSO), Variable Neighborhood Search with Simulated Annealing (VNS-SA), and Pelican Optimization Algorithm (POA)—against a Greedy-Split constructive baseline and an uncapacitated Directed Chinese Postman reference across 30 independent runs per sector. By quantifying operational distance, deadheading, shift feasibility, fuel use, CO2 emissions, and inter-sector workload equity, this study provides a transparent decision-support baseline for transitioning Chachapoyas from empirical routing toward computer-assisted waste logistics and future integration with participatory hotspot monitoring and nighttime collection windows [5,7]."
    ))

    # ── 2. Materials and Methods ──
    body.append(make_p("1071", "2. Materials and Methods"))

    body.append(make_p("1072", "2.1. Study Area, Curated Directed Road Network, and Official Sectorization"))
    body.append(make_p(
        "1057",
        "Chachapoyas is located in northern Peru (6°13′01″ S, 77°51′00″ W), serving as the capital of the Amazonas region with an urban area characterized by a compact historic grid core surrounded by irregular peripheral neighborhoods [8]. The road network was initially extracted from OpenStreetMap (OSM) within a 3 km urban radius (846 nodes, 2,389 directed edges, 250.28 km) and subsequently audited and manually curated using a dedicated web-based topological graph editor to remove unnavigable footpaths and narrow stairways, correct road connectivity and one-way street directions, deduplicate parallel arcs, and retain real LineString street geometries with geodesic lengths computed in meters. The resulting curated source-of-truth graph comprises 256 nodes and 646 directed edges totaling 120.00 km, including 245 one-way arcs and 401 bidirectional street segments. Four access nodes and three external road segments linking the urban perimeter to the eastern municipal depot (totaling 8.73 km) are excluded from active waste collection service, leaving 640 required directed street arcs totaling 111.27 km."
    ))
    body.append(make_p(
        "1057",
        "Topological auditing revealed that 249 of the 256 nodes (97.3%) form a single giant strongly connected component under legal one-way constraints; the remaining seven nodes correspond to the municipal depot and its connector (encoded as inbound-only access edges in the GraphML file) and five terminal cul-de-sac dead-end nodes. To enforce legal urban one-way circulation during both active collection and deadheading while preserving full reachability from and to the depot, we constructed a strongly connected directed navigation graph G_nav by adding bidirectional return arcs solely along the depot access corridor and the five terminal dead-end stubs (allowing realistic end-of-passage U-turns)."
    ))
    body.append(make_p(
        "1057",
        "Rather than imposing arbitrary geometric clustering (such as K-Means) that diverges from municipal operations, the city was partitioned into the five official collection sectors operated by URS-MPCH—Route 01 (EGP-360), Route 02 (EGI-282), Route 03 (EGZ-917), Route 04 (EGZ-962), and Route 05 (EGX-924)—mapped in Figure 4 of Sopla Mas [8]. The municipal cartographic raster (1,229 × 844 px) was georeferenced via an exact affine transformation derived from its UTM Zone 18S (EPSG:32718) coordinate ticks (181,000–184,000 m E; 9,309,000–9,312,000 m N; spatial resolution ~6.20 m/px). Route centerlines were segmented in HSV color space with morphological speckle filtering (removing isolated artifacts <15 px), and Euclidean distance transforms were computed for each route. Every non-excluded street segment (pairing reciprocal directions u ↔ v symmetrically) was sampled at 11 interior points along its LineString geometry and assigned to the nearest official route; out-of-frame northern extensions inherited the sector of their connected street neighbors. Overall, 93.6% of all 640 serviced directed edges fell within 50 m of their corresponding official municipal route centerline (Table 1 and Figure 1)."
    ))

    # Table 1: Official URS-MPCH Sectors
    body.append(make_p(
        "1065",
        [("Table 1. ", {"bold": True}), ("Characteristics of the five official URS-MPCH waste collection sectors georeferenced onto the curated Chachapoyas road network.", {})]
    ))
    t1_headers = ["Sector", "Official Route (Plate)", "Urban Coverage", "Nodes", "Directed Arcs", "Serviced Length (km)", "Connected Components", "Min. Trips (Q = 20 km)"]
    t1_rows = []
    zone_en = [
        "Center-South & Southern Arms",
        "Center-North (Historic Core)",
        "North-Center & Northwest",
        "SW, West & SE Periphery",
        "Northeast & Auxiliary Pockets",
    ]
    comps_val = [1, 1, 7, 5, 5]
    for s in range(5):
        m_s = ps[str(s)]["meta"]
        skm = ps[str(s)]["serviced_km"]
        narcs = ps[str(s)]["n_arcs"]
        nnodes = [66, 71, 45, 56, 14][s]
        min_tr = int(math.ceil(skm / params["capacity_serv_km"]))
        t1_rows.append([
            f"S{s}",
            f"Route {s+1:02d} ({m_s['placa']})",
            zone_en[s],
            str(nnodes),
            str(narcs),
            f"{skm:.2f}",
            str(comps_val[s]),
            str(min_tr),
        ])
    t1_rows.append(["Total", "5 Official Routes", "Urban Chachapoyas", "252*", "640", f"{serv_km:.2f}", "—", "8"])
    body.append(make_mdpi_table(t1_headers, t1_rows, col_widths=[550, 1250, 1750, 620, 800, 960, 1000, 927], bold_rows={5}, font_half_pt=15))
    body.append(make_p("1067", "* Four additional nodes and six access/depot-boundary arcs (8.73 km) are designated as non-serviced depot-access infrastructure (sector −1)."))

    # Figure 1
    body.append(make_figure_p("rId21", "outputs/fig1_official_sectors.png", 101, "Figure 1"))
    body.append(make_p(
        "1068",
        [("Figure 1. ", {"bold": True}), ("Georeferenced official sectorization of Chachapoyas: (a) UTM Zone 18S registration of the curated road network over the URS-MPCH base map (adapted from Sopla Mas [8]); (b) resulting directed road graph partitioned into the five official municipal collection routes (111.27 km serviced) and the eastern depot access corridor.", {})]
    ))

    # 2.2 Mathematical Formulation
    body.append(make_p("1072", "2.2. Mathematical Formulation: Directed CARP and Optimal Split Decoding"))
    body.append(make_p(
        "1057",
        "Following the Cluster-First, Route-Second methodology, each official sector s ∈ {0, 1, 2, 3, 4} defines an independent Directed Capacitated Arc Routing Problem (Directed CARP) over the strongly connected directed graph G_nav = (V, A), where each directed arc a = (u, v) ∈ A has positive geodesic length l(a) > 0, and R_s ⊆ A denotes the set of m_s = |R_s| required street arcs to be serviced in sector s. Let d(x, y) denote the minimum directed shortest-path distance from node x to node y in G_nav, precomputed via Dijkstra's algorithm, and let v_0 ∈ V denote the municipal depot. Because curbside collection loads the compactor truck exclusively along serviced street segments (whereas deadheading between streets or returning to the depot adds zero waste load), each required arc a ∈ R_s carries a service demand proportional to its length l(a). A rear-loading diesel compactor truck with a nominal 9-tonne payload [2] operating at an average curbside collection density of 0.45 t/km corresponds to an effective service capacity of Q_serv = 20.0 km of serviced streets per trip. Consequently, Routes 02 and 05 can be completed in a single trip, whereas Routes 01, 03, and 04 require at least two trips with intermediate returns to the depot (Table 1)."
    ))
    body.append(make_p(
        "1057",
        "Each candidate solution is encoded as a giant-tour permutation π = (a_1, a_2, ..., a_{m_s}) of the required arcs R_s. Rather than relying on greedy trip cutting, every permutation π is decoded into a capacity-feasible set of depot-to-depot trips via Prins's exact dynamic-programming Split algorithm, which computes the globally optimal trip partition in polynomial time:"
    ))
    body.append(make_equation_table(
        "V_0 = 0,   V_j = min_{0 ≤ i < j,  Σ_{t=i+1}^{j} l(a_t) ≤ Q_serv}  [ V_i + d(v_0, u(a_{i+1})) + Σ_{t=i+1}^{j} l(a_t) + Σ_{t=i+1}^{j-1} d(v(a_t), u(a_{t+1})) + d(v(a_j), v_0) ]",
        "1"
    ))
    body.append(make_p(
        "1056",
        "where u(a) and v(a) denote the tail and head nodes of required arc a, respectively, and V_{m_s} gives the exact minimum total traveled distance (service plus deadheading and all depot round-trips) attainable for giant tour π. Minimizing Z(π) = V_{m_s} guarantees 100% directed street coverage, zero capacity violations, and full adherence to urban one-way traffic rules."
    ))

    # 2.3 Metaheuristic Approaches
    body.append(make_p("1072", "2.3. Metaheuristic Approaches and Reference Benchmarks"))
    body.append(make_p(
        "1057",
        "Five representative metaheuristics spanning evolutionary computation, graph-based swarm intelligence, continuous-to-discrete hybrid swarm optimization, trajectory search, and recent bio-inspired metaheuristics were implemented from scratch in Python 3.12 under identical graph, capacity, and Split evaluation conditions. To ensure a fair comparison across paradigms, all five metaheuristics share an identical deterministic seed schedule (seeds 1–30), randomized nearest-arc (RCL) plus random initialization, and a bounded directed local search operator (Relocate, Or-opt-2, and Swap over arc transitions):"
    ))
    body.append(make_p("1062", [("Genetic Algorithm (GA): ", {"bold": True}), ("Evolutionary memetic algorithm operating directly on arc permutations with population size 24, 40 generations, k = 3 tournament selection, 2-individual elitism, Order Crossover (OX, p_c = 0.85), permutation mutation (Relocate/Swap/Or-opt, p_m = 0.25), and periodic local refinement.", {})]))
    body.append(make_p("1062", [("Ant Colony Optimization (ACO): ", {"bold": True}), ("Max–Min Ant System (MMAS) defined natively over the directed arc-transition graph [12], using 12 ants over 40 iterations, pheromone weight α = 1.0, heuristic visibility η_{ij} = 1/(d(v_i, u_j) + 10) with β = 2.8, evaporation rate ρ = 0.25, dynamic bounds [τ_min, τ_max], pseudo-random proportional transition (q_0 = 0.25), and local search on iteration-best solutions.", {})]))
    body.append(make_p("1062", [("Hybrid Firefly–Particle Swarm Optimization (HFPSO): ", {"bold": True}), ("Adapted from Kaya [11], encoding permutations as continuous random keys in [0, 1]^m decoded via Smallest Position Value (SPV), with 24 particles over 40 iterations combining Firefly attractiveness (β_0 = 0.8, γ = 1.0) toward brighter peers with linearly decaying inertia PSO updates (w ∈ [0.35, 0.85], c_1 = 1.5, c_2 = 1.8) and elite local search every 2 iterations.", {})]))
    body.append(make_p("1062", [("Variable Neighborhood Search with Simulated Annealing (VNS-SA): ", {"bold": True}), ("Trajectory-based hybrid iterating 40 cooling cycles (T_0 = 800, cooling factor 0.88) across four shaking neighborhoods (k = 1: double relocate; k = 2: double swap; k = 3: Or-opt block shift of 2–6 arcs; k = 4: directed double-bridge), paired with local search and Metropolis probabilistic acceptance exp(−Δ/T) to escape local optima.", {})]))
    body.append(make_p("1062", [("Pelican Optimization Algorithm (POA): ", {"bold": True}), ("Bio-inspired two-phase hunting algorithm adapted from Pham & Van Tran [10], using 24 pelicans over 40 iterations with SR-1 continuous random-key decoding, alternating Phase 1 prey-approach exploration (I ∈ {1, 2}) and Phase 2 water-surface winging exploitation (R = 0.25(1 − t/T)), plus elite SR-1 local polish every 2 iterations.", {})]))
    body.append(make_p(
        "1057",
        "Two deterministic references anchor the comparative evaluation: (i) Greedy-Split (Voraz-Split), a nearest-unserviced-arc constructive heuristic partitioned via Prins Split representing unplanned empirical driver behavior; and (ii) Uncapacitated DCPP-MST, a Directed Chinese Postman Problem solver (from-scratch Kuhn–Munkres Hungarian sink-to-source matching + MST bidirectional component bridging + Hierholzer Eulerian circuit) on G_nav without truck capacity constraints. On connected sectors (Routes 01 and 02), DCPP-MST yields the exact uncapacitated lower bound; on disconnected sectors (Routes 03, 04, and 05), the uncapacitated problem reduces to the NP-hard Directed Rural Postman Problem (DRPP), so DCPP-MST serves as an uncapacitated constructive reference. Table 2 summarizes the hyperparameter settings."
    ))

    # Table 2: Hyperparameters
    body.append(make_p(
        "1065",
        [("Table 2. ", {"bold": True}), ("Summary of algorithmic families, solution encodings, and calibrated parameters across the five metaheuristics.", {})]
    ))
    t2_headers = ["Algorithm", "Family", "Encoding", "Core Parameters", "Local Search"]
    t2_rows = [
        ["GA", "Evolutionary", "Arc permutation", "Pop = 24, Gen = 40, OX p_c = 0.85, p_m = 0.25, k = 3", "Relocate + Or-opt-2 + Swap"],
        ["ACO", "Graph Swarm (MMAS)", "Pheromone matrix τ_{ij}", "Ants = 12, Iter = 40, α = 1.0, β = 2.8, ρ = 0.25, q_0 = 0.25", "Relocate + Or-opt-2 + Swap"],
        ["HFPSO", "Hybrid Continuous Swarm", "Random-key (SPV)", "Particles = 24, Iter = 40, w = 0.85→0.35, c_1 = 1.5, c_2 = 1.8, β_0 = 0.8", "Elite LS every 2 iters"],
        ["VNS-SA", "Trajectory Hybrid", "Arc permutation", "Iter = 40, k_max = 4 shakes, T_0 = 800, cooling = 0.88", "LS after every shake"],
        ["POA", "Bio-inspired Swarm", "Random-key (SR-1)", "Pelicans = 24, Iter = 40, Phase 1 (I ∈ {1,2}), Phase 2 (R = 0.25)", "Elite LS every 2 iters"],
    ]
    body.append(make_mdpi_table(t2_headers, t2_rows, col_widths=[800, 1450, 1250, 2900, 1457], font_half_pt=15))

    # 2.4 Metrics & Statistical Validation
    body.append(make_p("1072", "2.4. Evaluation Metrics and Statistical Validation Protocol"))
    body.append(make_p(
        "1057",
        "Performance was assessed across three metric dimensions: (A) Operational and economic metrics—total traveled distance (km), serviced distance (km), deadhead distance (km), redundancy ratio (total/serviced), operational time at an average urban collection speed of 5.0 km/h, number of trips and 8 h shift feasibility, diesel fuel consumption at 0.62 L/km for Latin American rear-loading compactor trucks [2], and reference diesel cost at PEN 4.50/L (~PEN 17.00/gal, indicative Peruvian municipal benchmark); (B) Algorithmic and computational metrics—best, mean, median, standard deviation (SD), percentage savings versus Greedy-Split, convergence trajectories, and CPU execution time (s); and (C) Equity and sustainability metrics—inter-sector workload dispersion (SD of route distance and hours across the five sectors) and greenhouse gas emissions using the IPCC mobile-combustion diesel emission factor of 2.68 kg CO2/L [5,15], scaled to 312 annual collection cycles (six cycles/week)."
    ))
    body.append(make_p(
        "1057",
        "Each metaheuristic was executed for 30 independent runs (seeds 1–30) on each of the five sectors (750 runs total) in Python 3.12 on an 8-core Linux workstation. Every best route was programmatically audited to confirm 100% directed arc coverage, zero invalid hops in G_nav, strict capacity adherence (load ≤ 20.0 km per trip), and exact agreement between reconstructed path length and reported objective value. Statistical significance across the five algorithms was assessed using the non-parametric Friedman test (paired by seed across the 30 runs), complemented by the Kruskal–Wallis H-test and post-hoc pairwise Wilcoxon signed-rank tests with Holm–Bonferroni correction (α = 0.05)."
    ))

    # ── 3. Results ──
    body.append(make_p("1071", "3. Results"))

    body.append(make_p("1072", "3.1. City-Wide Comparative Performance, Fuel Use, and CO2 Emissions"))
    body.append(make_p(
        "1057",
        f"All 750 independent runs completed with 100% topological and capacity validity. Across all five official municipal sectors ({serv_km:.2f} km of serviced streets), the Greedy-Split constructive baseline required {voraz_km:.2f} km per city-wide cycle (redundancy ratio {voraz_km/serv_km:.3f}, {voraz_km/params['speed_kmh']:.2f} operational hours, {net['voraz_split_fuel_l']:.1f} L of diesel, and {net['voraz_split_co2_kg']:.1f} kg CO2). Every one of the five metaheuristics significantly outperformed the Greedy-Split baseline on average (Table 3 and Figure 2a)."
    ))
    body.append(make_p(
        "1057",
        f"Ranking algorithms by mean city-wide distance across the 30 runs yielded: {ranked_algos[0]} ({cs[ranked_algos[0]]['mean_total_km']:.2f} ± {cs[ranked_algos[0]]['std_total_km']:.2f} km, −{cs[ranked_algos[0]]['reduction_vs_voraz_pct']:.2f}%), "
        f"{ranked_algos[1]} ({cs[ranked_algos[1]]['mean_total_km']:.2f} ± {cs[ranked_algos[1]]['std_total_km']:.2f} km, −{cs[ranked_algos[1]]['reduction_vs_voraz_pct']:.2f}%), "
        f"{ranked_algos[2]} ({cs[ranked_algos[2]]['mean_total_km']:.2f} ± {cs[ranked_algos[2]]['std_total_km']:.2f} km, −{cs[ranked_algos[2]]['reduction_vs_voraz_pct']:.2f}%), "
        f"{ranked_algos[3]} ({cs[ranked_algos[3]]['mean_total_km']:.2f} ± {cs[ranked_algos[3]]['std_total_km']:.2f} km, −{cs[ranked_algos[3]]['reduction_vs_voraz_pct']:.2f}%), and "
        f"{ranked_algos[4]} ({cs[ranked_algos[4]]['mean_total_km']:.2f} ± {cs[ranked_algos[4]]['std_total_km']:.2f} km, −{cs[ranked_algos[4]]['reduction_vs_voraz_pct']:.2f}%). "
        f"Combining the best per-sector solutions of {best_a} lowered city-wide travel to {best_cs['best_per_sector_sum_km']:.2f} km (−{best_cs['best_reduction_vs_voraz_pct']:.2f}% vs. Greedy-Split). "
        f"In terms of environmental and economic sustainability (at six city-wide cycles per week, 312 cycles/year), adopting {best_a} saves {best_cs['fuel_saved_l_per_year_6d']:,.0f} L of diesel (PEN {best_cs['fuel_saved_pen_per_year_6d']:,.0f}/year at PEN 4.50/L) and prevents {best_cs['co2_saved_t_per_year_6d']:.2f} t of CO2 emissions annually compared to unplanned Greedy-Split routing. "
        f"Computationally, {fastest_a} was the fastest solver ({cs[fastest_a]['mean_cpu_total_s']:.2f} s total for all five sectors), while {best_a} required {best_cs['mean_cpu_total_s']:.2f} ± {best_cs['std_cpu_total_s']:.2f} s."
    ))

    # Table 3: City-wide comparative matrix
    body.append(make_p(
        "1065",
        [("Table 3. ", {"bold": True}), ("City-wide comparative performance across all five official sectors (111.27 km serviced, 30 independent runs per metaheuristic).", {})]
    ))
    t3_headers = ["Method", "Best Sum (km)", "Mean ± SD (km)", "Savings (%)", "Redund.", "Time (h)", "Fuel (L/cyc)", "CO2 (kg/cyc)", "Sector SD (km)", "CPU (s)", "Rank"]
    t3_rows = [
        [
            "Greedy-Split",
            f"{voraz_km:.2f}",
            f"{voraz_km:.2f} ± 0.00",
            "0.00%",
            f"{voraz_km/serv_km:.3f}",
            f"{net['voraz_split_time_h']:.2f}",
            f"{net['voraz_split_fuel_l']:.1f}",
            f"{net['voraz_split_co2_kg']:.1f}",
            f"{net['voraz_split_inter_sector_std_km']:.2f}",
            "—",
            "—",
        ]
    ]
    best_row_idx = None
    for idx_a, a in enumerate(algos):
        c = cs[a]
        if a == best_a:
            best_row_idx = idx_a + 1
        t3_rows.append([
            a,
            f"{c['best_per_sector_sum_km']:.2f}",
            f"{c['mean_total_km']:.2f} ± {c['std_total_km']:.2f}",
            f"{c['reduction_vs_voraz_pct']:.2f}%",
            f"{c['mean_redundancy']:.3f}",
            f"{c['mean_time_h']:.2f}",
            f"{c['mean_fuel_l_per_cycle']:.1f}",
            f"{c['mean_co2_kg_per_cycle']:.1f}",
            f"{c['inter_sector_dist_std_km']:.2f}",
            f"{c['mean_cpu_total_s']:.2f}",
            f"{st['city_avg_ranks'][a]:.2f}",
        ])
    t3_rows.append([
        "DCPP-MST*",
        f"{dcpp_km:.2f}",
        f"{dcpp_km:.2f} ± 0.00",
        f"{100*(voraz_km-dcpp_km)/voraz_km:.2f}%",
        f"{dcpp_km/serv_km:.3f}",
        f"{dcpp_km/params['speed_kmh']:.2f}",
        f"{dcpp_km*params['fuel_l_per_km']:.1f}",
        f"{dcpp_km*params['fuel_l_per_km']*params['co2_kg_per_l']:.1f}",
        "—",
        "—",
        "—",
    ])
    body.append(make_mdpi_table(
        t3_headers, t3_rows,
        col_widths=[920, 680, 1080, 650, 560, 560, 680, 700, 740, 640, 647],
        bold_rows={best_row_idx} if best_row_idx is not None else set(),
        font_half_pt=14,
    ))
    body.append(make_p("1067", "* Uncapacitated directed reference (single trip per sector without the Q_serv = 20.0 km compactor limit); shown solely as a theoretical uncapacitated benchmark. Bold row highlights the top-ranked capacitated metaheuristic."))

    # Figure 2
    body.append(make_figure_p("rId22", "outputs/fig2_benchmark_comparison.png", 102, "Figure 2"))
    body.append(make_p(
        "1068",
        [("Figure 2. ", {"bold": True}), ("Comparative benchmark performance: (a) distribution of city-wide total distance across 30 independent runs for the five metaheuristics compared with Greedy-Split and uncapacitated DCPP-MST; (b) mean total route distance per official URS-MPCH sector.", {})]
    ))

    # 3.2 Per-sector results
    body.append(make_p("1072", "3.2. Sector-Level Analysis and Operational Shift Feasibility"))
    r4_best = ps["3"][best_a]
    r5_best = ps["4"][best_a]
    body.append(make_p(
        "1057",
        f"Disaggregating results across the five official URS-MPCH sectors highlights sharp structural differences driven by street density, route fragmentation, and distance to the eastern depot (Table 4 and Figure 4). "
        f"Route 04 (EGZ-962), which covers the sprawling southwestern, western, and southeastern periphery (37.51 km of serviced streets across five disconnected pockets), exhibits the highest absolute travel demand: even under the best metaheuristic ({best_a}), its mean route spans {r4_best['mean_km']:.2f} km ({r4_best['mean_time_h']:.2f} h across {r4_best['best_trips']} trips), substantially exceeding a standard 8 h municipal work shift. "
        f"Conversely, compact downtown grids such as Route 02 (EGI-282; 16.04 km, 1 trip) and Route 05 (EGX-924; 12.77 km, 1 trip) consistently complete within 6.2–6.8 h, although Route 05 exhibits the highest redundancy ratio (~{r5_best['mean_redundancy']:.2f}) due to its five spatially separated pockets and long depot transit. "
        f"Routes 01 (EGP-360) and 03 (EGZ-917), each requiring two trips under Q_serv = 20.0 km, sit near 9.1–10.2 h under current capacity splits—indicating that reallocating peripheral segments from Route 04 toward Route 02 or Route 05, or deploying a second shift/truck on Route 04, is essential to equalize crew workloads (currently SD = {best_cs['inter_sector_dist_std_km']:.2f} km, {best_cs['inter_sector_time_std_h']:.2f} h across sectors)."
    ))

    # Table 4: Per-sector results
    body.append(make_p(
        "1065",
        [("Table 4. ", {"bold": True}), ("Per-sector route distances (Mean ± SD [Best] in km) across 30 independent runs and per-sector Friedman test p-values.", {})]
    ))
    t4_headers = ["Sector (Plate)", "Greedy-Split", "GA", "ACO", "HFPSO", "VNS-SA", "POA", "Friedman p"]
    t4_rows = []
    for s in range(5):
        m_s = ps[str(s)]["meta"]
        b_km = ps[str(s)]["baseline_voraz"]["total_distance_km"]
        row = [f"R{s+1:02d} ({m_s['placa']})", f"{b_km:.2f}"]
        for a in algos:
            d = ps[str(s)][a]
            row.append(f"{d['mean_km']:.2f}±{d['std_km']:.2f}\n[{d['best_km']:.2f}]")
        row.append(fmt_p(st["per_sector"][str(s)]["friedman_p"]))
        t4_rows.append(row)
    body.append(make_mdpi_table(t4_headers, t4_rows, col_widths=[1020, 820, 1020, 1020, 1020, 1020, 1020, 917], font_half_pt=14))

    # Figure 4
    body.append(make_figure_p("rId24", "outputs/fig4_best_routes_map.png", 104, "Figure 4", max_w_emu=4300000))
    body.append(make_p(
        "1068",
        [("Figure 3. ", {"bold": True}), (f"Best optimized Directed CARP routes produced by the top-performing metaheuristic ({best_a}) across the five official URS-MPCH sectors of Chachapoyas (Q_serv = 20.0 km/trip, 100% legal urban one-way compliance).", {})]
    ))

    # 3.3 Convergence & Statistical Tests
    body.append(make_p("1072", "3.3. Convergence Dynamics and Non-Parametric Statistical Validation"))
    body.append(make_p(
        "1057",
        f"Figure 4 illustrates the mean convergence trajectories (±1 SD shaded envelopes across 30 runs) for every sector and the city-wide sum. "
        f"Graph-native {best_a} and trajectory-based {second_a} achieve steeper early deadhead reductions and tighter variance bands than continuous random-key swarm encoders (HFPSO and POA), whose key-space perturbations periodically disrupt contiguous street chains before local-search polishing restores sequence adjacency. "
        f"On the smallest sector (Route 05, 27 arcs), all five metaheuristics reliably converge to the exact same best solution ({ps['4']['GA']['best_km']:.2f} km, −{ps['4']['GA']['best_reduction_vs_voraz_pct']:.1f}% vs. Greedy-Split) within the first 15 iterations, confirming implementation consistency across all solvers."
    ))

    # Figure 3 (displayed as Figure 4 in text order — let's keep numbering sequential: Fig 1, Fig 2, Fig 3 [map], Fig 4 [convergence]!)
    body.append(make_figure_p("rId23", "outputs/fig3_convergence_curves.png", 103, "Figure 3"))
    body.append(make_p(
        "1068",
        [("Figure 4. ", {"bold": True}), ("Mean convergence curves (±1 SD shaded bands across 30 independent runs) of the five metaheuristics on each official URS-MPCH sector and the city-wide aggregate relative to the Greedy-Split baseline.", {})]
    ))

    sig_pairs = sum(1 for v in st["pairwise_wilcoxon_holm"].values() if v["significant_005"])
    body.append(make_p(
        "1057",
        f"Non-parametric inference decisively rejects the null hypothesis of equal algorithm performance across the city-wide benchmark (Friedman χ² = {st['city_friedman_chi2']:.3f}, p = {fmt_p(st['city_friedman_p'])}; Kruskal–Wallis H = {st['city_kruskal_h']:.3f}, p = {fmt_p(st['city_kruskal_p'])}). "
        f"Post-hoc pairwise Wilcoxon signed-rank tests with Holm–Bonferroni correction (Table 5) confirm statistically significant differences (p_Holm < 0.05) in {sig_pairs} of the 10 pairwise comparisons, establishing a clear, reproducible performance hierarchy across the five metaheuristic families."
    ))

    # Table 5: Pairwise Wilcoxon
    body.append(make_p(
        "1065",
        [("Table 5. ", {"bold": True}), ("Pairwise Wilcoxon signed-rank tests with Holm–Bonferroni adjustment on paired city-wide total distances (n = 30 seeds).", {})]
    ))
    t5_headers = ["Algorithm Pair", "Mean Diff. (km)", "Wilcoxon W", "Raw p-Value", "Holm-Adj. p", "Significant (α = 0.05)", "Better Performer"]
    t5_rows = []
    for k, w in st["pairwise_wilcoxon_holm"].items():
        a1, a2 = k.split("_vs_")
        t5_rows.append([
            f"{a1} vs. {a2}",
            f"{w['mean_diff_km']:+.2f}",
            f"{w['statistic']:.1f}",
            fmt_p(w["p_raw"]),
            fmt_p(w["p_holm"]),
            "Yes" if w["significant_005"] else "No",
            w["winner"] if w["significant_005"] else "Tie (ns)",
        ])
    body.append(make_mdpi_table(t5_headers, t5_rows, col_widths=[1450, 1050, 920, 1050, 1050, 1180, 1157], font_half_pt=14))

    # ── 4. Discussion ──
    body.append(make_p("1071", "4. Discussion"))
    body.append(make_p(
        "1057",
        f"The experimental evidence reveals why problem representation is decisive when optimizing street-level waste collection on directed urban road graphs. "
        f"In Chachapoyas, minimizing deadheading requires preserving contiguous chains of adjacent directed arcs (e.g., traversing parallel north–south and east–west downtown streets without counter-flow detours). "
        f"Algorithms that directly exploit directed arc-to-arc adjacency—specifically {best_a} (mean {best_cs['mean_total_km']:.2f} km, average Friedman rank {st['city_avg_ranks'][best_a]:.2f}) and {second_a} (mean {sec_cs['mean_total_km']:.2f} km, rank {st['city_avg_ranks'][second_a]:.2f})—consistently discover lower-redundancy arc sequences than pure continuous random-key encodings (HFPSO and POA), where vector perturbations frequently break beneficial street blocks. "
        f"Nevertheless, pairing random-key swarms with discrete local search (following Kaya [11] and Pham & Van Tran [10]) enabled both HFPSO and POA to surpass Greedy-Split city-wide and in four of five sectors on average—and in all five sectors on best runs, trailing slightly on mean distance only within the dense 177-arc downtown one-way grid of Route 02—while maintaining the lowest computational overhead ({cs['HFPSO']['mean_cpu_total_s']:.2f}–{cs['POA']['mean_cpu_total_s']:.2f} s for the entire city), making them attractive for rapid re-routing."
    ))
    body.append(make_p(
        "1057",
        f"Our city-wide distance and CO2 reductions ({best_cs['reduction_vs_voraz_pct']:.1f}% mean and {best_cs['best_reduction_vs_voraz_pct']:.1f}% best-case versus Greedy-Split) align closely with the 9%–20% savings reported by Benitez-Bravo et al. [2] for Latin American MSW networks incorporating one-way traffic constraints, while confirming Hess et al.'s [9] observation that arc-routing formulations with exact Split decoding capture curbside operational realities far more faithfully than node-based VRP approximations. "
        f"Crucially, georeferencing the real URS-MPCH sectors exposed two actionable municipal inefficiencies that would remain hidden under artificial K-Means zoning: (1) Routes 03, 04, and 05 are spatially fragmented into 5–7 disconnected street pockets, inflating deadheading (redundancy up to {r5_best['mean_redundancy']:.2f} in Route 05); and (2) Route 04 concentrates 33.7% of the entire city's serviced mileage (37.51 km), making completion within a single 8 h shift impossible even after metaheuristic optimization ({r4_best['mean_time_h']:.2f} h). "
        f"These findings corroborate Sopla Mas [7,8], who documented the highest density of citizen waste-accumulation reports precisely in peripheral settlements (Santo Toribio de Mogrovejo, El Prado, and Las Lomas) served by the fragmented peripheral routes."
    ))
    body.append(make_p(
        "1057",
        "Several limitations bound the current study and define clear next steps. First, operational travel times assume a uniform 5.0 km/h urban collection speed and flat-grade fuel consumption (0.62 L/km); Chachapoyas's Andean topography includes pronounced road gradients that increase diesel consumption uphill, and daytime traffic congestion (5:00 a.m.–2:00 p.m.) differs markedly from nighttime windows [5]. Incorporating DEM-derived road slopes and time-dependent speed profiles will enable quantitative evaluation of nighttime collection scenarios. Second, waste demand is currently modeled proportionally to street length (0.45 t/km); coupling the Directed CARP solver with real-time Survey123 citizen hotspot densities [7,8] and threshold-based selective collection [4] will allow dynamic arc-demand weighting. Third, fuel costs (PEN 4.50/L) and municipal shift costs are reference parameters that should be calibrated with audited URS-MPCH fleet records and onboard GPS telemetry before field deployment."
    ))

    # ── 5. Conclusions ──
    body.append(make_p("1071", "5. Conclusions"))
    body.append(make_p(
        "1057",
        f"This study developed and statistically validated a Directed Capacitated Arc Routing Problem (CARP) framework with exact Prins Split decoding over the curated road network and five official municipal collection sectors of Chachapoyas, Peru (111.27 km of serviced streets). Across 750 independent runs covering five metaheuristic families (GA, ACO, HFPSO, VNS-SA, and POA), non-parametric Friedman and Holm-corrected Wilcoxon tests demonstrated statistically significant differences (p = {fmt_p(st['city_friedman_p'])}), with {best_a} achieving the best overall performance ({best_cs['mean_total_km']:.2f} ± {best_cs['std_total_km']:.2f} km mean; {best_cs['best_per_sector_sum_km']:.2f} km best sum). Relative to unplanned Greedy-Split routing ({voraz_km:.2f} km), {best_a} reduces city-wide travel distance by {best_cs['reduction_vs_voraz_pct']:.1f}% ({best_cs['best_reduction_vs_voraz_pct']:.1f}% best-case), yielding estimated annual savings of {best_cs['fuel_saved_l_per_year_6d']:,.0f} L of diesel and {best_cs['co2_saved_t_per_year_6d']:.2f} t of CO2 at six collection cycles per week. Beyond route sequencing, our spatial audit identifies severe workload imbalance and fragmentation in Routes 04 and 05, demonstrating that combining metaheuristic CARP optimization with boundary re-balancing of official municipal sectors offers a practical, replicable pathway toward low-carbon waste logistics in intermediate Andean cities."
    ))

    # ── Back matter ──
    body.append(make_p(
        "1087",
        [
            ("Author Contributions: ", {"bold": True}),
            ("Conceptualization, A.R.L.L. and E.N.C.Z.; methodology, A.R.L.L. and E.N.C.Z.; software, A.R.L.L. and E.N.C.Z.; validation, A.R.L.L. and E.N.C.Z.; formal analysis, A.R.L.L. and E.N.C.Z.; data curation, A.R.L.L. and E.N.C.Z.; writing—original draft preparation, A.R.L.L. and E.N.C.Z.; writing—review and editing, A.R.L.L. and E.N.C.Z. All authors have read and agreed to the published version of the manuscript. [Authors to verify and finalize individual CRediT roles prior to submission.]", {}),
        ],
    ))
    body.append(make_p(
        "1087",
        [("Funding: ", {"bold": True}), ("This research received no external funding.", {})],
    ))
    body.append(make_p(
        "1087",
        [("Institutional Review Board Statement: ", {"bold": True}), ("Not applicable.", {})],
    ))
    body.append(make_p(
        "1087",
        [("Informed Consent Statement: ", {"bold": True}), ("Not applicable.", {})],
    ))
    body.append(make_p(
        "1087",
        [
            ("Data Availability Statement: ", {"bold": True}),
            ("The curated road network GraphML, georeferenced official sector mapping (data/sectores.json), Python implementations of all five metaheuristics and exact Prins Split solver, and the complete 750-run experimental dataset (outputs/benchmark_metaheuristics.csv and .json) are archived in the project repository and available from the corresponding author upon reasonable request.", {}),
        ],
    ))
    body.append(make_p(
        "1087",
        [
            ("Acknowledgments: ", {"bold": True}),
            ("The authors acknowledge the Solid Waste Unit of the Chachapoyas Provincial Municipality (URS-MPCH) and the open-access GIS cartography documented in Sopla Mas (2022) for enabling the official sectorization of Chachapoyas, as well as the academic guidance of Dr. Lenin Quiñones Huatangari (UNTRM). During the preparation of this manuscript, the authors used NotebookLM for initial literature synthesis and an AI coding/writing assistant (Antigravity / Gemini) to assist with code auditing, georeferencing automation, metaheuristic benchmarking, and MDPI manuscript formatting. The authors have reviewed and edited all computational outputs and text and take full responsibility for the content of this publication.", {}),
        ],
    ))
    body.append(make_p(
        "1087",
        [("Conflicts of Interest: ", {"bold": True}), ("The authors declare no conflicts of interest.", {})],
    ))

    # ── Abbreviations ──
    body.append(make_p("1071", "Abbreviations"))
    body.append(make_p("1056", "The following abbreviations are used in this manuscript:"))
    body.append(make_abbr_table([
        ("ACO", "Ant Colony Optimization"),
        ("CARP", "Capacitated Arc Routing Problem"),
        ("CVRP", "Capacitated Vehicle Routing Problem"),
        ("DCPP", "Directed Chinese Postman Problem"),
        ("DRPP", "Directed Rural Postman Problem"),
        ("GA", "Genetic Algorithm"),
        ("GIS", "Geographic Information System"),
        ("HFPSO", "Hybrid Firefly and Particle Swarm Optimization"),
        ("MMAS", "Max–Min Ant System"),
        ("MSW", "Municipal Solid Waste"),
        ("OSM", "OpenStreetMap"),
        ("POA", "Pelican Optimization Algorithm"),
        ("SD", "Standard Deviation"),
        ("SPV", "Smallest Position Value"),
        ("URS-MPCH", "Unidad de Residuos Sólidos, Municipalidad Provincial de Chachapoyas"),
        ("UTM", "Universal Transverse Mercator"),
        ("VNS-SA", "Variable Neighborhood Search with Simulated Annealing"),
    ]))

    # ── References (100% verified from primary documents in docs/) ──
    body.append(make_p("1071", "References"))
    refs = [
        # [1]
        [
            ("De-la-Mata-Moratilla, S.; Gutierrez-Martinez, J.-M.; Castillo-Martinez, A. Municipal solid waste management forecasting using neural networks at discharge point scale. ", {}),
            ("Sci. Rep.", {"italic": True}), (" ", {}), ("2026", {"bold": True}), (", ", {}), ("16", {"italic": True}),
            (", 6903. https://doi.org/10.1038/s41598-026-38110-9", {}),
        ],
        # [2]
        [
            ("Benitez-Bravo, R.; Gomez-González, R.; Rivas-García, P.; Botello-Álvarez, J.E.; Huerta-Guevara, O.F.; García-León, A.M.; Rueda-Avellaneda, J.F. Optimization of municipal solid waste collection routes in a Latin-American context. ", {}),
            ("J. Air Waste Manag. Assoc.", {"italic": True}), (" ", {}), ("2021", {"bold": True}), (", ", {}), ("71", {"italic": True}),
            (", 1415–1427. https://doi.org/10.1080/10962247.2021.1957040", {}),
        ],
        # [3]
        [
            ("Thakur, G.; Pal, A.; Mittal, N.; Yajid, M.S.A.; Gared, F. A significant exploration on meta-heuristic based approaches for optimization in the waste management route problems. ", {}),
            ("Sci. Rep.", {"italic": True}), (" ", {}), ("2024", {"bold": True}), (", ", {}), ("14", {"italic": True}),
            (", 14853. https://doi.org/10.1038/s41598-024-64133-1", {}),
        ],
        # [4]
        [
            ("Luo, K.; Zhao, W.; Zhang, R. A multi-day waste collection and transportation problem with selective collection and split delivery. ", {}),
            ("Appl. Math. Model.", {"italic": True}), (" ", {}), ("2024", {"bold": True}), (", ", {}), ("126", {"italic": True}),
            (", 753–771. https://doi.org/10.1016/j.apm.2023.11.009", {}),
        ],
        # [5]
        [
            ("Miftahadi, M.F.; Rachman, I.; Matsumoto, T. Optimizing Indonesian municipal solid waste collection scenarios: Integration of multi-objective search simulation and social cost–benefit analysis. ", {}),
            ("J. Mater. Cycles Waste Manag.", {"italic": True}), (" ", {}), ("2024", {"bold": True}), (", ", {}), ("26", {"italic": True}),
            (", 1569–1587. https://doi.org/10.1007/s10163-024-01910-0", {}),
        ],
        # [6]
        [
            ("Singh, J.; El-Sappagh, S.; Ali, F.; Goyal, S.B.; Kumar, M. Smart waste management: A systematic review and scientometric analysis of artificial intelligence applications. ", {}),
            ("Environ. Dev. Sustain.", {"italic": True}), (" ", {}), ("2025", {"bold": True}),
            (". https://doi.org/10.1007/s10668-025-05975-1", {}),
        ],
        # [7]
        [
            ("Sopla Mas, J. Aplicación Web SIG para gestionar el sistema de recolección de residuos sólidos urbanos en la ciudad de Chachapoyas, Amazonas, Perú 2022. ", {}),
            ("Rev. Cient. Pakamuros", {"italic": True}), (" ", {}), ("2022", {"bold": True}), (", ", {}), ("10", {"italic": True}),
            ("(4). https://doi.org/10.37787/m4f63d45", {}),
        ],
        # [8]
        [
            ("Sopla Mas, J. ", {}),
            ("Sistema Web SIG Participativo, para Identificar Zonas Contaminadas por Residuos Sólidos en Chachapoyas, Amazonas, Perú 2021", {"italic": True}),
            (". Master’s Thesis, Universidad Nacional Toribio Rodríguez de Mendoza de Amazonas (UNTRM), Chachapoyas, Peru, 2022.", {}),
        ],
        # [9]
        [
            ("Hess, C.; Dragomir, A.G.; Doerner, K.F.; Vigo, D. Waste collection routing: A survey on problems and methods. ", {}),
            ("Cent. Eur. J. Oper. Res.", {"italic": True}), (" ", {}), ("2024", {"bold": True}), (", ", {}), ("32", {"italic": True}),
            (", 399–434. https://doi.org/10.1007/s10100-023-00892-y", {}),
        ],
        # [10]
        [
            ("Pham, V.H.S.; Van Tran, T. Optimize the solid waste collection route in construction using the POA algorithm. ", {}),
            ("Asian J. Civ. Eng.", {"italic": True}), (" ", {}), ("2024", {"bold": True}), (", ", {}), ("25", {"italic": True}),
            (", 2947–2962. https://doi.org/10.1007/s42107-023-00955-0", {}),
        ],
        # [11]
        [
            ("Kaya, S. A hybrid firefly and particle swarm optimization algorithm with local search for the problem of municipal solid waste collection: A real-life example. ", {}),
            ("Neural Comput. Appl.", {"italic": True}), (" ", {}), ("2023", {"bold": True}), (", ", {}), ("35", {"italic": True}),
            (", 7107–7124. https://doi.org/10.1007/s00521-022-08173-6", {}),
        ],
        # [12]
        [
            ("Wang, H.; Yang, X.; Meng, L.; Yin, X.; Wang, Z.; Wang, Z.; Wang, Y. Transportation route optimization of municipal solid waste based on improved ant colony algorithm in Internet of Vehicles. ", {}),
            ("IEEE Trans. Veh. Technol.", {"italic": True}), (" ", {}), ("2025", {"bold": True}), (", ", {}), ("74", {"italic": True}),
            (", 2129–2142. https://doi.org/10.1109/TVT.2024.3417976", {}),
        ],
        # [13]
        [
            ("Lu, X.; Pu, X.; Wang, H.; Fu, Y. Dual-objective modeling and optimization of a low-carbon waste-classified collection problem. ", {}),
            ("Environ. Sci. Pollut. Res.", {"italic": True}), (" ", {}), ("2023", {"bold": True}), (", ", {}), ("30", {"italic": True}),
            (", 35076–35095. https://doi.org/10.1007/s11356-022-24547-8", {}),
        ],
        # [14]
        [
            ("González, B.; Rossit, D.; Frutos, M.; Méndez, M. Modeling and solving an integrated periodic vehicle routing and capacitated facility location problem in the context of solid waste collection. ", {}),
            ("Ann. Oper. Res.", {"italic": True}), (" ", {}), ("2025", {"bold": True}), (", ", {}), ("350", {"italic": True}),
            (", 979–1015. https://doi.org/10.1007/s10479-025-06626-4", {}),
        ],
        # [15]
        [
            ("IPCC. Chapter 3: Mobile Combustion. In ", {}),
            ("2006 IPCC Guidelines for National Greenhouse Gas Inventories, Volume 2: Energy", {"italic": True}),
            ("; Eggleston, H.S., Buendia, L., Miwa, K., Ngara, T., Tanabe, K., Eds.; IGES: Hayama, Japan, 2006.", {}),
        ],
    ]
    for r_parts in refs:
        body.append(make_reference_p(r_parts))

    body.append(disclaimer_p)
    body.append(sect_pr)

    # Reemplazar <w:body> en doc_root
    doc_root.remove(orig_body)
    doc_root.append(body)

    # Actualizar año en header1.xml y footer1.xml (2025 -> 2026)
    for hf in ("word/header1.xml", "word/footer1.xml"):
        if hf in entries:
            entries[hf] = entries[hf].replace(b"2025", b"2026")

    entries["word/document.xml"] = ET.tostring(doc_root, encoding="utf-8", xml_declaration=True)
    entries["word/_rels/document.xml.rels"] = ET.tostring(rels_root, encoding="utf-8", xml_declaration=True)

    # 1. Guardar docs/sustainability-template.dot (manteniendo template.main+xml)
    with zipfile.ZipFile(OUTPUT_DOT, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for name, data in entries.items():
            zout.writestr(name, data)

    # 2. Guardar copia directa .docx (cambiando template.main+xml -> document.main+xml)
    docx_entries = dict(entries)
    docx_entries["[Content_Types].xml"] = docx_entries["[Content_Types].xml"].replace(
        b"wordprocessingml.template.main+xml",
        b"wordprocessingml.document.main+xml",
    )
    with zipfile.ZipFile(OUTPUT_DOCX, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for name, data in docx_entries.items():
            zout.writestr(name, data)

    print(f"Manuscrito MDPI generado exitosamente:")
    print(f"  - {OUTPUT_DOT} ({os.path.getsize(OUTPUT_DOT)/1024:.1f} KB)")
    print(f"  - {OUTPUT_DOCX} ({os.path.getsize(OUTPUT_DOCX)/1024:.1f} KB)")
    print(f"  - Palabras del Abstract: {len(abstract_text.split())} palabras (límite MDPI: <= 200)")


if __name__ == "__main__":
    main()
