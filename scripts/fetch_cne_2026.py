#!/usr/bin/env python3
"""Recolector de resultados de las Elecciones Seccionales 2026 (CNE Ecuador).

Portal: https://actas2027.cne.gob.ec/ ("Consulta Ciudadana de Actas", una
SPA Next.js). El portal consume un API JSON público:

  BASE = https://d1kex206m88q6n.cloudfront.net/v1
  GET /archivos?limit=N[&tipo=...]       Lista (más reciente primero) de los
                                          archivos de resultados que publica
                                          el CNE cada ~5 min, uno por dignidad
                                          (source_system "nfs", carpeta
                                          "resultados2027").
  GET /actas/{acta_id}/documento          Devuelve {url} firmada (S3, 300 s)
                                          al documento: .txt para los archivos
                                          de resultados, .pdf para actas JRV.
  GET /actas?numero=N&pregunta=DIGNIDAD   Busca el acta JRV escaneada (PDF).
  GET /catalogos/geografia                Catálogo territorial con códigos.
  GET /catalogos/geografia?juntas=COD     Juntas (JRV) esperadas por cantón.

Los archivos de resultados son pipe-separated, una fila por acta x opción:
  COD_DIGNIDAD|COD_PROVINCIA|COD_CANTON|COD_CIRCUNSCRIPCION|COD_PARROQUIA|
  COD_ZONA|NUM_JUNTA|SEX_JUNTA|COD_ACTA|NUM_PARTIDO|COD_CANDIDATO (o
  COD_PARTIDO en vocales)|NUM_SUF_ACTA|BLANCOS|NULOS|FIN_RESULTADO

Los archivos NO traen nombres de candidatos ni de organizaciones. Los nombres
de PREFECTO y ALCALDE se leen (OCR) del texto IMPRESO de un acta JRV escaneada
por circunscripción, cuyo número coincide con COD_ACTA; el orden impreso de
candidatos coincide con el orden de filas del archivo, y se valida cruzando
el número de lista impreso con NUM_PARTIDO. Si la validación falla se prueba
con otra acta; si ninguna valida, la circunscripción queda fuera y se reporta.

VOCALES DE JUNTA PARROQUIAL: el archivo solo trae votos por organización
(COD_PARTIDO), no por candidato, así que no es posible identificar a los
vocales electos con datos oficiales estructurados. No se emiten filas
VOCAL_JUNTA; se reporta la cobertura en el README.

NOMBRES PREVIOS: antes de hacer OCR se reutilizan los nombres ya validados del
JSON de salida existente (o de --nombres-previos), emparejando por
(dignidad, cod_provincia, cod_canton, lista). Solo se hace OCR en las
circunscripciones con alguna lista sin nombre previo, y de esa lectura se
toman únicamente las listas que faltaban.

CARRERAS DEFINIDAS: cada fila de PREFECTO/ALCALDE lleva, con el mismo valor
para toda la circunscripción:
  actas_contadas   actas de la circunscripción presentes en el archivo
  actas_esperadas  JRV del catálogo /catalogos/geografia?juntas= (null si el
                   catálogo no trae el cantón)
  definido         regla conservadora:
                     faltantes = max(0, esperadas - contadas)
                     cota = faltantes x (máximo de votos válidos, suma de votos
                            de candidatos, observado en UNA sola acta)
                     definido = faltantes == 0 o margen(1.º - 2.º) > cota
                   esperadas null -> false. Si el portal declara resultados
                   oficiales/proclamados (algún archivo vigente cuyo tipo,
                   estado o nombre contenga OFICIAL, PROCLAM o DEFINITIV),
                   escrutinio.estado = "oficial" y definido = true en todas.

Requisitos: Python 3.10+ (stdlib) y, solo si hay que leer nombres por OCR, los
binarios `pdftoppm`, `pdfinfo` (poppler-utils) y `tesseract` con idioma `spa`
(apt-get install poppler-utils tesseract-ocr tesseract-ocr-spa).

Uso:
  python3 scripts/fetch_cne_2026.py            # todo el flujo
  python3 scripts/fetch_cne_2026.py --refresh  # vuelve a pedir el listado de
                                               # archivos (nuevo corte)
  python3 scripts/fetch_cne_2026.py --solo-readme  # regenera el README desde
                                                   # el JSON y raw/resumen_corrida.json

Es re-ejecutable: cachea respuestas crudas en data/sources/cne-2026/raw/ y
hace una pausa de cortesía entre requests.
"""
import argparse
import csv
import difflib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, OrderedDict, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "sources" / "cne-2026"
RAW = OUT_DIR / "raw"
PORTAL = "https://actas2027.cne.gob.ec/"
BASE = "https://d1kex206m88q6n.cloudfront.net/v1"
PAUSE = 0.4
UA = "SIGEL-fetch-cne/1.0 (+datos abiertos)"

DIGNIDADES = {
    "PREFECTO": {"tipo": "PREFECTO_Y_VICEPREFECTO", "pregunta": "PREFECTO Y VICEPREFECTO"},
    "ALCALDE": {"tipo": "ALCALDE", "pregunta": "ALCALDE"},
    "VOCAL_JUNTA": {"tipo": "VOCALES_DE_JUNTA_PARROQUIAL_RURAL", "pregunta": None},
}
PROVINCIAS_EXTERIOR = {"0", "26", "27", "28"}
GALAPAGOS = "20"
MARCAS_OFICIAL = re.compile(r"OFICIAL|PROCLAM|DEFINITIV", re.I)
MAX_INTENTOS_ACTA = 25   # actas JRV a probar por circunscripción
LECTURAS_CONSENSO = 3    # lecturas OCR validadas para el consenso de nombres…
LECTURAS_CONSENSO_MAX = 5  # …ampliadas a 5 si algún nombre no tiene mayoría

_last = [0.0]


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def _pause():
    dt = time.time() - _last[0]
    if dt < PAUSE:
        time.sleep(PAUSE - dt)
    _last[0] = time.time()


def http_get(url, binary=False, retries=4):
    for i in range(retries):
        _pause()
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                data = r.read()
                return data if binary else data.decode("utf-8")
        except urllib.error.HTTPError as e:
            if e.code in (404, 400):
                raise
            log(f"  HTTP {e.code} en {url[:100]} (intento {i + 1})")
        except (urllib.error.URLError, TimeoutError) as e:
            log(f"  error de red {e} (intento {i + 1})")
        time.sleep(1.5 * 2 ** i)
    raise RuntimeError(f"no se pudo descargar {url[:120]}")


def api(path, cache=None):
    """GET JSON del API; si `cache` (ruta relativa en RAW) existe, se reutiliza."""
    if cache:
        p = RAW / cache
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
    data = json.loads(http_get(BASE + path))
    if cache:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def documento(acta_id, dest):
    """Descarga el documento (txt/pdf) de un acta del API, con caché."""
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    meta = api(f"/actas/{urllib.parse.quote(acta_id)}/documento")
    data = http_get(meta["url"], binary=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return dest


# --------------------------------------------------------------------------
# Catálogos y archivos de resultados
# --------------------------------------------------------------------------

def cargar_geografia():
    g = api("/catalogos/geografia", cache="catalogos/geografia.json")
    n = g["niveles"]
    prov = {p["codigo"]: p["nombre"] for p in n["provincia"]}
    cant = {c["codigo"]: (c["cod_provincia"], c["nombre"]) for c in n["canton"]}
    parr = {p["codigo"]: (p["cod_canton"], p["nombre"], p.get("est_parroquia", "")) for p in n["parroquia"]}
    return g, prov, cant, parr


def juntas_esperadas(cant):
    """{cod_canton: [(parroquia, circ, zona, junta, sexo), ...]} desde el catálogo."""
    out = {}
    for cod, (cp, _) in sorted(cant.items(), key=lambda x: int(x[0])):
        if cp in PROVINCIAS_EXTERIOR:
            continue
        d = api(f"/catalogos/geografia?juntas={cod}", cache=f"catalogos/juntas_{cod}.json")
        out[cod] = [tuple(j) for j in (d.get("juntas") or [])]
    return out


def ultimo_archivo(tipo, refresh):
    cache = f"archivos/ultimo_{tipo}.json"
    if refresh and (RAW / cache).exists():
        (RAW / cache).unlink()
    d = api(f"/archivos?limit=5&tipo={tipo}", cache=cache)
    arch = [a for a in d.get("archivos", []) if a.get("nombre_archivo", "").startswith(tipo + "_")
            and a.get("estado") == "VIGENTE"]
    if not arch:
        raise RuntimeError(f"no hay archivos de resultados para {tipo}")
    arch.sort(key=lambda a: a["nombre_archivo"], reverse=True)
    return arch[0]


def leer_resultados(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        rd = csv.reader(f, delimiter="|")
        header = next(rd)
        for r in rd:
            if len(r) == len(header):
                rows.append(dict(zip(header, r)))
    return header, rows


# --------------------------------------------------------------------------
# OCR de nombres impresos en el acta JRV
# --------------------------------------------------------------------------

def _ocr_lines(img_path):
    """OCR (tesseract, TSV) de un recorte; devuelve [(top, bottom, texto)] por línea."""
    out = subprocess.run(["tesseract", str(img_path), "-", "-l", "spa", "--psm", "6", "tsv"],
                         capture_output=True, text=True).stdout
    lines = {}
    for r in csv.DictReader(io.StringIO(out), delimiter="\t", quoting=csv.QUOTE_NONE):
        if r.get("level") != "5" or not (r.get("text") or "").strip():
            continue
        k = (r["block_num"], r["par_num"], r["line_num"])
        top, h = int(r["top"]), int(r["height"])
        L = lines.setdefault(k, {"top": top, "bot": top + h, "w": []})
        L["top"] = min(L["top"], top)
        L["bot"] = max(L["bot"], top + h)
        L["w"].append((int(r["left"]), r["text"]))
    res = [(L["top"], L["bot"], " ".join(t for _, t in sorted(L["w"]))) for L in lines.values()]
    return sorted(res)


def _raster_crop(pdf, page, x0, y0, x1, y1, dpi=200):
    """Rasteriza un recorte (fracciones de página) con pdftoppm -x -y -W -H."""
    info = subprocess.run(["pdfinfo", "-f", str(page), "-l", str(page), str(pdf)],
                          capture_output=True, text=True).stdout
    m = re.search(rf"Page\s+{page} size:\s+([\d.]+) x ([\d.]+)", info) or \
        re.search(r"Page size:\s+([\d.]+) x ([\d.]+)", info)
    w_pt, h_pt = float(m.group(1)), float(m.group(2))
    W, H = w_pt / 72 * dpi, h_pt / 72 * dpi
    tmp = Path(tempfile.mkdtemp())
    subprocess.run(["pdftoppm", "-r", str(dpi), "-png", "-gray", "-f", str(page), "-l", str(page),
                    "-x", str(int(W * x0)), "-y", str(int(H * y0)),
                    "-W", str(int(W * (x1 - x0))), "-H", str(int(H * (y1 - y0))),
                    "-singlefile", str(pdf), str(tmp / "p")], check=True)
    return tmp / "p.png", tmp


def _agrupar(names, nums, gap=28):
    """Agrupa líneas de nombre en candidatos (salto vertical) y les asigna
    el número de lista impreso a su izquierda."""
    cands = []
    for top, bot, txt in names:
        if cands and top - cands[-1]["bot"] < gap:
            cands[-1]["txt"].append(txt)
            cands[-1]["bot"] = bot
        else:
            cands.append({"top": top, "bot": bot, "txt": [txt], "num": []})
    for top, bot, txt in nums:
        for i, c in enumerate(cands):
            nxt = cands[i + 1]["top"] if i + 1 < len(cands) else 10 ** 9
            if c["top"] - 15 <= top < nxt - 15:
                c["num"].append(txt)
                break
    return cands


def limpiar_nombre(s):
    s = unicodedata.normalize("NFC", s.upper())
    s = re.sub(r"[^A-ZÁÉÍÓÚÜÑ' .-]", " ", s)
    s = re.sub(r"\s+", " ", s).strip(" .-'")
    return s


def norm_lista(txt):
    """'2-6-21-62' -> '002006021062' (formato NUM_PARTIDO)."""
    t = re.sub(r"[^0-9-]", "", txt)
    parts = [p for p in t.split("-") if p]
    if not parts or any(len(p) > 3 for p in parts):
        return None
    return "".join(p.zfill(3) for p in parts)


def lista_legible(num_partido):
    parts = [str(int(num_partido[i:i + 3])) for i in range(0, len(num_partido), 3)]
    return "-".join(parts)


def ocr_candidatos(pdf, esperados):
    """Devuelve lista de {'nombre','lista_ocr'} en orden impreso."""
    cache = pdf.with_suffix(".ocr.json")
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    for b in ("tesseract", "pdftoppm", "pdfinfo"):
        if not shutil.which(b):
            raise SystemExit(f"Falta el binario '{b}' para el OCR de nombres (ver docstring).")
    out = []
    # Página 1: bloque de candidatos bajo "VOTACIÓN OBTENIDA..."
    # Página 2 (continuación cuando hay > 6 candidatos): desde la cabecera.
    for page, y0 in ((1, 0.43), (2, 0.175)):
        if page == 2 and len(out) >= esperados:
            break
        img_n, t1 = _raster_crop(pdf, page, 0.195, y0, 0.37, 0.865)
        img_l, t2 = _raster_crop(pdf, page, 0.145, y0, 0.198, 0.865)
        names = _ocr_lines(img_n)
        nums = _ocr_lines(img_l)
        shutil.rmtree(t1, ignore_errors=True)
        shutil.rmtree(t2, ignore_errors=True)
        for c in _agrupar(names, nums):
            nombre = limpiar_nombre(" ".join(c["txt"]))
            if len(nombre) < 4:
                continue
            out.append({"nombre": nombre, "lista_ocr": "".join(c["num"])})
    cache.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def buscar_pdf_acta(numero, pregunta, fila):
    q = urllib.parse.urlencode({"numero": numero, "pregunta": pregunta})
    d = api(f"/actas?{q}", cache=f"busquedas/{pregunta.replace(' ', '_')}_{numero}.json")
    for a in d.get("actas", []):
        if a.get("estado") != "VIGENTE" or a.get("document_kind", "pdf") != "pdf":
            continue
        if str(a.get("junta", fila["NUM_JUNTA"])).lstrip("0") != fila["NUM_JUNTA"].lstrip("0"):
            continue
        if a.get("sexo") and a["sexo"] != fila["SEX_JUNTA"]:
            continue
        return a
    return None


def nombres_circunscripcion(dig, circ_key, actas_ordenadas):
    """Intenta leer nombres desde hasta MAX_INTENTOS_ACTA actas de la circunscripción.
    actas_ordenadas: lista de (cod_acta, filas_del_acta_en_orden)."""
    pregunta = DIGNIDADES[dig]["pregunta"]
    intentos, lecturas = [], []
    def hay_mayoria():
        for cod in lecturas[0][0]:
            if Counter(l[0][cod] for l in lecturas).most_common(1)[0][1] * 2 <= len(lecturas):
                return False
        return True

    for cod_acta, filas in actas_ordenadas[:MAX_INTENTOS_ACTA]:
        if len(lecturas) >= LECTURAS_CONSENSO_MAX or (len(lecturas) >= LECTURAS_CONSENSO and hay_mayoria()):
            break
        a = buscar_pdf_acta(cod_acta, pregunta, filas[0])
        if not a:
            intentos.append(f"acta {cod_acta}: PDF no encontrado")
            continue
        pdf = RAW / "actas_pdf" / dig / f"{cod_acta}.pdf"
        try:
            documento(a["acta_id"], pdf)
        except Exception as e:  # noqa: BLE001
            intentos.append(f"acta {cod_acta}: descarga falló ({e})")
            continue
        cands = ocr_candidatos(pdf, len(filas))
        if len(cands) != len(filas):
            intentos.append(f"acta {cod_acta}: OCR leyó {len(cands)} candidatos, archivo tiene {len(filas)}")
            continue
        chequeadas = coinciden = 0
        for c, f in zip(cands, filas):
            n = norm_lista(c["lista_ocr"])
            if n:
                chequeadas += 1
                coinciden += n == f["NUM_PARTIDO"]
        if chequeadas == 0 or coinciden < max(1, (chequeadas + 1) // 2):
            intentos.append(f"acta {cod_acta}: listas impresas no validan ({coinciden}/{chequeadas})")
            continue
        lecturas.append(({f["COD_CANDIDATO"]: c["nombre"] for c, f in zip(cands, filas)},
                         {"acta": cod_acta, "acta_id": a["acta_id"],
                          "listas_validadas": f"{coinciden}/{chequeadas}"}))
    if not lecturas:
        return None, None, intentos
    # Consenso: por candidato, el nombre con mayoría estricta entre las lecturas
    # válidas; sin mayoría, la variante más parecida al conjunto (medoide por
    # difflib), que descarta las lecturas con ruido de sellos o recortes.
    nombres, discrepancias = {}, {}
    for cod in lecturas[0][0]:
        votos = Counter(l[0][cod] for l in lecturas)
        n = max(votos.values())
        top = max((a for a in votos if votos[a] == n),
                  key=lambda a: (sum(c * difflib.SequenceMatcher(None, a, b).ratio()
                                     for b, c in votos.items()), -len(a)))
        # recorta tokens de los bordes que aparecen en menos de la mitad de lecturas
        # (apoyo difuso: cuenta lecturas con un token similar >= 0.75)
        def apoyo(t):
            return sum(any(difflib.SequenceMatcher(None, t, u).ratio() >= 0.75
                           for u in l[0][cod].split()) for l in lecturas)
        toks = top.split()
        while len(toks) > 2 and apoyo(toks[-1]) * 2 < len(lecturas):
            toks.pop()
        while len(toks) > 2 and apoyo(toks[0]) * 2 < len(lecturas):
            toks.pop(0)
        nombres[cod] = " ".join(toks)
        if len(votos) > 1:
            discrepancias[cod] = dict(votos)
    traza = {"actas": [l[1] for l in lecturas], "discrepancias": discrepancias}
    return nombres, traza, intentos


# --------------------------------------------------------------------------
# Flujo principal
# --------------------------------------------------------------------------

def esperadas_circunscripcion(dig, cp, cc, juntas, cant):
    """JRV del catálogo para la circunscripción (None si el catálogo no la trae)."""
    if dig == "ALCALDE":
        return len(juntas[cc]) if cc in juntas else None
    cods = [k for k, (p, _) in cant.items() if p == cp]
    if not cods or any(k not in juntas for k in cods):
        return None
    return sum(len(juntas[k]) for k in cods)


def estado_definicion(orden, actas, esperadas, oficial):
    """Regla conservadora de carrera definida. Devuelve un dict con
    actas_contadas, actas_esperadas, faltantes, max_validos_acta, cota, margen
    y definido."""
    contadas = len(actas)
    max_acta = max((sum(int(x["FIN_RESULTADO"] or 0) for x in filas) for filas in actas.values()), default=0)
    margen = orden[0][1] - orden[1][1] if len(orden) > 1 else (orden[0][1] if orden else 0)
    faltantes = max(0, esperadas - contadas) if esperadas is not None else None
    cota = faltantes * max_acta if faltantes is not None else None
    if oficial:
        definido = True
    elif esperadas is None:
        definido = False
    else:
        definido = faltantes == 0 or margen > cota
    return {"actas_contadas": contadas, "actas_esperadas": esperadas, "faltantes": faltantes,
            "max_validos_acta": max_acta, "cota": cota, "margen": margen, "definido": definido}


def nombres_previos_por_lista(path):
    """{(dignidad, cod_provincia, cod_canton, lista): candidato} del JSON existente."""
    if not path or not Path(path).exists():
        return {}
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    out = {}
    for f in d.get("filas", []):
        if f.get("dignidad") in ("PREFECTO", "ALCALDE") and f.get("candidato"):
            out[(f["dignidad"], f["cod_provincia"], f["cod_canton"], f["lista"])] = f["candidato"]
    return out


def agregar(dig, rows, prov, cant, nombres_cache, previos, juntas, oficial):
    """Agrega votos por circunscripción y candidato; asigna nombres (previos u OCR)."""
    nivel_canton = dig == "ALCALDE"
    circ = OrderedDict()
    for r in rows:
        key = (r["COD_PROVINCIA"], r["COD_CANTON"] if nivel_canton else None)
        c = circ.setdefault(key, {"actas": OrderedDict(), "votos": Counter(), "partido": {}})
        c["actas"].setdefault(r["COD_ACTA"], []).append(r)
        c["votos"][r["COD_CANDIDATO"]] += int(r["FIN_RESULTADO"] or 0)
        c["partido"][r["COD_CANDIDATO"]] = r["NUM_PARTIDO"]
    filas, anomalias, trazas, definicion = [], [], {}, {}
    origen = Counter()
    for (cp, cc), c in sorted(circ.items(), key=lambda x: (int(x[0][0]), int(x[0][1] or 0))):
        etiqueta = prov.get(cp, cp) + (f" / {cant.get(cc, (None, cc))[1]}" if cc else "")
        candidatos = set(c["votos"])
        completas = [(k, v) for k, v in c["actas"].items() if {x["COD_CANDIDATO"] for x in v} == candidatos]
        # actas con más votos primero: mejor legibilidad estadística no aplica,
        # usamos orden por COD_ACTA (determinista).
        completas.sort(key=lambda kv: int(kv[0]))
        ck = f"{dig}|{cp}|{cc}"
        # 1) nombres ya validados en el JSON previo, emparejados por lista
        nombres = {cand: previos[(dig, cp, cc, lista_legible(c["partido"][cand]))]
                   for cand in candidatos if (dig, cp, cc, lista_legible(c["partido"][cand])) in previos}
        traza, intentos = None, []
        if len(nombres) == len(candidatos):
            traza = {"fuente": "nombres validados del JSON previo (emparejados por lista)"}
            origen["previo"] += 1
        else:
            # 2) OCR (caché de raw/ o lectura nueva) solo para las listas sin nombre previo
            if ck in nombres_cache:
                ocr, traza_ocr = nombres_cache[ck]["nombres"], nombres_cache[ck]["traza"]
            else:
                ocr, traza_ocr, intentos = nombres_circunscripcion(dig, ck, completas)
                if ocr:
                    nombres_cache[ck] = {"nombres": ocr, "traza": traza_ocr}
            if ocr:
                faltan = sorted(candidatos - set(nombres))
                for cand in faltan:
                    nombres[cand] = ocr[cand]
                traza = dict(traza_ocr, listas_por_ocr=[lista_legible(c["partido"][k]) for k in faltan])
                origen["ocr"] += 1
            else:
                nombres = None
        if not nombres:
            anomalias.append(f"{dig} {etiqueta}: sin nombres validados por OCR; circunscripción omitida. "
                             + "; ".join(intentos))
            continue
        trazas[ck] = traza
        validos = sum(c["votos"].values())
        orden = sorted(c["votos"].items(), key=lambda kv: (-kv[1], kv[0]))
        det = estado_definicion(orden, c["actas"], esperadas_circunscripcion(dig, cp, cc, juntas, cant), oficial)
        contadas, esperadas, definido = det["actas_contadas"], det["actas_esperadas"], det["definido"]
        definicion[ck] = dict(det, dignidad=dig, cod_provincia=cp, provincia=prov.get(cp, cp), cod_canton=cc,
                              canton=cant[cc][1] if cc else None, validos=validos,
                              primero=orden[0][1] if orden else 0,
                              segundo=orden[1][1] if len(orden) > 1 else 0)
        empate = len(orden) > 1 and orden[0][1] == orden[1][1]
        if empate:
            anomalias.append(f"{dig} {etiqueta}: empate en el primer lugar ({orden[0][1]} votos); "
                             "no se marca electo.")
        if validos == 0:
            anomalias.append(f"{dig} {etiqueta}: 0 votos válidos registrados.")
        for i, (cand, v) in enumerate(orden, 1):
            filas.append({
                "dignidad": dig,
                "cod_provincia": cp, "provincia": prov.get(cp, cp),
                "cod_canton": cc, "canton": cant[cc][1] if cc else None,
                "cod_parroquia": None, "parroquia": None,
                "candidato": nombres[cand], "binomio": None,
                "organizacion": None, "lista": lista_legible(c["partido"][cand]),
                "votos": v, "pct_validos": round(100 * v / validos, 2) if validos else 0.0,
                "electo": i == 1 and not empate and validos > 0, "orden": i,
                "actas_contadas": contadas, "actas_esperadas": esperadas, "definido": definido,
            })
    log(f"  {dig}: nombres previos en {origen['previo']} circunscripciones, OCR en {origen['ocr']}")
    return filas, anomalias, trazas, circ, definicion

# --------------------------------------------------------------------------
# README (generado desde los datos)
# --------------------------------------------------------------------------

def _n(x):
    return "—" if x is None else f"{x:,}".replace(",", " ")


def _pct(x):
    return "—" if x is None else f"{x:.2f}".replace(".", ",")


def _lugar(d):
    return d["provincia"] if d["dignidad"] == "PREFECTO" else f"{d['canton']} ({d['provincia'].title()})"


def escribir_readme(out, meta):
    """Escribe README.md a partir del JSON de salida y de raw/resumen_corrida.json."""
    cob, res, arch = meta["cobertura"], meta["resumen"], meta["archivos"]
    defi = list(meta["definicion"].values())
    filas = out["filas"]
    oficial = out["escrutinio"]["estado"] == "oficial"
    por_dig = Counter(f["dignidad"] for f in filas)
    n_electos = sum(f["electo"] for f in filas)
    cert = sorted(a.get("certificada_en") or "" for a in arch.values())[-1][:16].replace("T", " a las ")
    L = []
    w = L.append
    w("# CNE — Elecciones Seccionales 2026: resultados ejecutivos\n")
    w("Resultados de **PREFECTO** y **ALCALDE** de las elecciones seccionales del\n"
      "29 de noviembre de 2026, tomados del portal oficial del CNE\n"
      f"<{PORTAL}> (\"Consulta Ciudadana de Actas\").\n")
    w("- Archivo de datos: `resultados_ejecutivos.json` (contrato SIGEL).\n"
      "- Recolector: `scripts/fetch_cne_2026.py` (re-ejecutable; caché cruda en\n"
      "  `raw/`, ignorada por git por su tamaño: archivos de resultados y PDF).\n"
      "- Este README lo **genera el recolector** desde los datos\n"
      "  (`python3 scripts/fetch_cne_2026.py --solo-readme`); no se edita a mano.\n")
    w("## Estado del escrutinio y fecha de corte\n")
    w("| Dignidad | Actas en el archivo | JRV en el catálogo del CNE | % |\n|---|---:|---:|---:|")
    for dig, lab in (("PREFECTO", "PREFECTO (sin Galápagos)"), ("ALCALDE", "ALCALDE"),
                     ("VOCAL_JUNTA", "VOCALES JUNTA PARROQUIAL RURAL")):
        c = cob[dig]
        p = _pct(c["pct"]) if dig != "ALCALDE" else f"**{_pct(c['pct'])}** (`actas_pct`)"
        w(f"| {lab} | {_n(c['actas_en_archivo'])} | {_n(c['juntas_esperadas'])} | {p} |")
    w("")
    if oficial:
        w("- **Estado: oficial.** Algún archivo vigente del portal declara resultados\n"
          "  oficiales/proclamados; por regla, `definido: true` en todas las filas.")
    else:
        w("- **Estado: provisional.** El portal publica los archivos de resultados en vivo,\n"
          "  cada ~5 minutos (todos los archivos vigentes son de tipo `ESCRUTINIO`), y no\n"
          "  declara proclamación ni resultados oficiales. Tampoco indica fecha de\n"
          "  posesión (`posesion: null`).")
    nombres = [f"`{arch[d]['nombre_archivo']}`" for d in ("PREFECTO", "ALCALDE", "VOCAL_JUNTA") if d in arch]
    w(f"- **Corte:** archivos {', '.join(nombres[:-1])} y {nombres[-1]} (hora de Ecuador en el\n"
      f"  nombre; certificados hasta el {cert} UTC). Descarga: {out['fecha_descarga']}.")
    exceso = [d for d in defi if d["actas_esperadas"] is not None and d["actas_contadas"] > d["actas_esperadas"]]
    exc_p = sum(d["dignidad"] == "PREFECTO" for d in exceso)
    exc_a = sum(d["dignidad"] == "ALCALDE" for d in exceso)
    w("- **Denominador:** son las JRV del catálogo `/catalogos/geografia?juntas=`.\n"
      f"  En {exc_p} provincias y {exc_a} cantones el archivo trae **más** actas que las\n"
      "  JRV del catálogo (probablemente juntas especiales añadidas después). Los\n"
      "  porcentajes son, por tanto, aproximados.")
    comp = Counter(d["dignidad"] for d in defi if d["faltantes"] == 0)
    tot = Counter(d["dignidad"] for d in defi)
    w(f"- Con el 100 % de las actas del catálogo: {comp['ALCALDE']} de {tot['ALCALDE']} cantones (ALCALDE) y\n"
      f"  {comp['PREFECTO']} de {tot['PREFECTO']} provincias (PREFECTO).\n")

    w("## Carreras definidas (`definido`)\n")
    w("Cada fila de PREFECTO y ALCALDE lleva tres campos, con el mismo valor para toda\n"
      "su circunscripción:\n\n"
      "- `actas_contadas`: actas de la circunscripción presentes en el archivo de resultados.\n"
      "- `actas_esperadas`: JRV del catálogo `/catalogos/geografia?juntas=` (null si el\n"
      "  catálogo no trae la circunscripción).\n"
      "- `definido`: regla **conservadora**, sin estimaciones:\n"
      "  - `faltantes = max(0, actas_esperadas − actas_contadas)`;\n"
      "  - `cota = faltantes × máximo de votos válidos (suma de votos de candidatos)\n"
      "    observado en una sola acta de la circunscripción`;\n"
      "  - `definido = faltantes == 0 o margen(1.º − 2.º) > cota`;\n"
      "  - `actas_esperadas` null → `false`;\n"
      "  - si el portal declara resultados oficiales/proclamados (un archivo vigente cuyo\n"
      "    tipo, estado o nombre contenga OFICIAL, PROCLAM o DEFINITIV),\n"
      "    `escrutinio.estado = \"oficial\"` y `definido: true` en todas las filas.\n\n"
      "Límite de la regla: cuando el archivo ya trae tantas o más actas que el catálogo,\n"
      "`faltantes` es 0 aunque pudieran existir juntas no catalogadas.\n")
    nd = sorted((d for d in defi if not d["definido"]),
                key=lambda d: (d["dignidad"] != "PREFECTO", int(d["cod_provincia"]), int(d["cod_canton"] or 0)))
    cnt_def = Counter(d["dignidad"] for d in defi if d["definido"])
    w(f"Definidas: **{cnt_def['PREFECTO']} de {tot['PREFECTO']}** prefecturas y "
      f"**{cnt_def['ALCALDE']} de {tot['ALCALDE']}** alcaldías.\n")
    w(f"### Carreras NO definidas ({len(nd)})\n")
    if nd:
        w("En ellas `electo: true` indica solo quién lidera en este corte.\n")
        w("| Dignidad | Circunscripción | Actas contadas / esperadas | Faltantes | Margen 1.º−2.º | Cota (faltantes × máx. por acta) |\n"
          "|---|---|---:|---:|---:|---:|")
        for d in nd:
            w(f"| {d['dignidad']} | {_lugar(d)} | {_n(d['actas_contadas'])} / {_n(d['actas_esperadas'])} | "
              f"{_n(d['faltantes'])} | {_n(d['margen'])} | {_n(d['cota'])} "
              f"({_n(d['faltantes'])} × {_n(d['max_validos_acta'])}) |")
        w("")
    else:
        w("Ninguna: todas las carreras están definidas en este corte.\n")

    w("## Endpoints utilizados\n")
    w("El portal es una SPA Next.js. Su bundle (`/_next/static/chunks/*.js`) apunta a\n"
      "un API JSON público:\n\n"
      "| Endpoint | Uso |\n|---|---|\n"
      f"| `GET {BASE}/archivos?limit=5&tipo=<DIGNIDAD>` | Último archivo de resultados por dignidad (`ALCALDE`, `PREFECTO_Y_VICEPREFECTO`, `VOCALES_DE_JUNTA_PARROQUIAL_RURAL`) |\n"
      "| `GET …/v1/actas/{acta_id}/documento` | URL firmada en S3 (válida 300 s) al `.txt` de resultados o al `.pdf` del acta JRV |\n"
      "| `GET …/v1/actas?numero=<COD_ACTA>&pregunta=<DIGNIDAD>` | Localiza el PDF escaneado de un acta JRV |\n"
      "| `GET …/v1/catalogos/geografia` | Catálogo territorial con códigos (provincia, cantón, parroquia, dignidad) |\n"
      "| `GET …/v1/catalogos/geografia?juntas=<cod_canton>` | JRV esperadas por cantón (denominador de % y `actas_esperadas`) |\n")
    w("Cada archivo de resultados tiene una fila por acta × opción, en formato\n"
      "pipe-separated:\n"
      "`COD_DIGNIDAD|COD_PROVINCIA|COD_CANTON|COD_CIRCUNSCRIPCION|COD_PARROQUIA|COD_ZONA|NUM_JUNTA|SEX_JUNTA|COD_ACTA|NUM_PARTIDO|COD_CANDIDATO|NUM_SUF_ACTA|BLANCOS|NULOS|FIN_RESULTADO`.\n"
      "Los votos del JSON son la suma de `FIN_RESULTADO` por candidato y\n"
      "circunscripción. `pct_validos` se calcula sobre la suma de votos de todos los\n"
      "candidatos, es decir, los válidos sin blancos ni nulos.\n")
    w("### Nombres de candidatos (OCR)\n")
    w("Los archivos de resultados **no** traen nombres de candidatos ni de\n"
      "organizaciones; solo `COD_CANDIDATO` y `NUM_PARTIDO`. Los nombres se obtienen así:\n\n"
      "1. Se toma un acta JRV completa de la circunscripción, cuyo número coincide con\n"
      "   `COD_ACTA`.\n"
      "2. Se rasteriza el PDF (`pdftoppm`) y se aplica OCR (`tesseract -l spa`) al\n"
      "   **texto impreso** del nombre y del número de lista. El orden impreso coincide\n"
      "   con el orden de filas del archivo.\n"
      "3. Se valida cada lectura: el número de candidatos debe coincidir y los números\n"
      f"   de lista impresos deben coincidir con `NUM_PARTIDO` en al menos la mitad de\n"
      f"   los legibles. Si no valida, se prueba otra acta (hasta {MAX_INTENTOS_ACTA}).\n"
      f"4. Se hace un consenso entre {LECTURAS_CONSENSO} lecturas validadas, ampliadas a "
      f"{LECTURAS_CONSENSO_MAX} si algún nombre\n"
      "   no tiene mayoría: gana la variante más frecuente y se recortan los tokens de\n"
      "   borde con poco apoyo.\n")
    tr = meta.get("trazas_ocr", {})
    n_prev = sum("fuente" in t for t in tr.values() if t)
    n_ocr = sum("actas" in t for t in tr.values() if t)
    w(f"**Reutilización entre cortes:** antes de hacer OCR, el recolector reutiliza los\n"
      "nombres ya validados del JSON anterior, emparejando por\n"
      "(`dignidad`, `cod_provincia`, `cod_canton`, `lista`); solo hace OCR para listas\n"
      f"sin nombre previo. En este corte: {n_prev} circunscripciones con todos los nombres\n"
      f"reutilizados y {n_ocr} con lectura OCR. Las trazas quedan en\n"
      "`raw/resumen_corrida.json` y `raw/nombres_ocr.json`.\n")
    w("### Campos con valores fijos\n")
    w("- `organizacion`: **null.** El portal no publica nombres ni siglas de\n"
      "  organizaciones. `lista` lleva el número (o los números, en alianzas) impreso\n"
      "  en el acta, por ejemplo `\"2-12-20\"`, derivado de `NUM_PARTIDO`.\n"
      "- `binomio`: **null.** El acta de PREFECTO solo imprime el nombre de la o del\n"
      "  prefecto, no el del binomio viceprefecto.\n"
      "- `cod_parroquia` / `parroquia`: null para PREFECTO y ALCALDE.\n")
    w("## Conteos\n")
    rv = res["VOCAL_JUNTA"]
    w("| | Esperado | Obtenido |\n|---|---:|---:|\n"
      f"| Provincias con prefecto electo | 23 (Galápagos no tiene prefectura) | **{res['PREFECTO']['con_electo']}** |\n"
      f"| — de ellas, con carrera definida | — | **{res['PREFECTO'].get('definidas', cnt_def['PREFECTO'])}** |\n"
      f"| Cantones con alcalde electo | 221 | **{res['ALCALDE']['con_electo']}** (ver nota) |\n"
      f"| — de ellos, con carrera definida | — | **{res['ALCALDE'].get('definidas', cnt_def['ALCALDE'])}** |\n"
      f"| Parroquias rurales con vocales electos | {rv['parroquias_con_datos']} con datos de "
      f"{rv['parroquias_rurales_catalogo']} en el catálogo | **0** (ver vacíos) |\n"
      f"| Filas en `filas` | — | {_n(len(filas))} ({_n(por_dig['PREFECTO'])} PREFECTO, "
      f"{_n(por_dig['ALCALDE'])} ALCALDE; {_n(n_electos)} `electo:true`) |\n")
    w("**Nota sobre 222 cantones:** el catálogo del CNE y el archivo de ALCALDE\n"
      "incluyen **SEVILLA DON BOSCO** (Morona Santiago, código 927), cantón posterior\n"
      "al listado de 221 que usa SIGEL. Además, la grafía del CNE difiere en\n"
      "\"GRAL.A.ELIZALDE\" y \"YAGUACHI\" (en SIGEL: Gral. A. Erizalde / Yahuachi). Los\n"
      "nombres territoriales se conservan tal como los publica el CNE.\n")
    w("## Vacíos y anomalías\n")
    items = [("**VOCAL_JUNTA: sin filas.** El archivo\n"
              "   `VOCALES_DE_JUNTA_PARROQUIAL_RURAL_*.txt` solo trae votos **por\n"
              "   organización** (`COD_PARTIDO`), no por candidato. Por eso no se puede\n"
              "   identificar con datos oficiales estructurados a los vocales electos ni al más\n"
              "   votado (presidente de junta). Tampoco se estima por reparto de escaños.\n"
              f"   El archivo cubre {rv['parroquias_con_datos']} de las {rv['parroquias_rurales_catalogo']} "
              "parroquias rurales del catálogo.")]
    cerr = sorted((d for d in defi if d["definido"] and d["margen"] < 100), key=lambda d: d["margen"])
    if cerr:
        items.append("**Carreras definidas pero muy cerradas** (margen menor a 100 votos): "
                     + "; ".join(f"{_lugar(d)} ({_n(d['primero'])} vs. {_n(d['segundo'])})" for d in cerr) + ".")
    emp = [a for a in meta.get("anomalias", []) if "empate" in a]
    items.append(f"**Empates en el primer lugar:** {len(emp)}." + (" " + " ".join(emp) if emp else ""))
    otras = [a for a in meta.get("anomalias", []) if "empate" not in a]
    if otras:
        items.append("**Otras anomalías del recolector:** " + " ".join(otras))
    if any(f["candidato"] == "NABORALVAREZ" for f in filas):
        items.append("**Calidad del OCR:** nombre a revisar **\"NABORALVAREZ\"** (Chone), con\n"
                     "   probable espacio faltante (\"NABOR ALVAREZ\"); se deja como lo leyó el OCR.")
    for i, t in enumerate(items, 1):
        w(f"{i}. {t}")
    w("\n## Reproducir\n")
    w("```bash\n"
      "sudo apt-get install -y poppler-utils tesseract-ocr tesseract-ocr-spa  # solo si hace falta OCR\n"
      "python3 scripts/fetch_cne_2026.py               # usa la caché de raw/\n"
      "python3 scripts/fetch_cne_2026.py --refresh     # toma el corte más reciente\n"
      "python3 scripts/fetch_cne_2026.py --solo-readme # regenera solo este README\n"
      "```\n")
    w(f"Los hosts `actas2027.cne.gob.ec`, `{urllib.parse.urlparse(BASE).netloc}` y el bucket\n"
      f"S3 del CNE deben ser accesibles. Pausa de cortesía: {str(PAUSE).replace('.', ',')} s entre requests.")
    (OUT_DIR / "README.md").write_text("\n".join(L) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--refresh", action="store_true", help="pedir el listado de archivos más reciente")
    ap.add_argument("--nombres-previos", default=str(OUT_DIR / "resultados_ejecutivos.json"),
                    help="JSON con nombres ya validados a reutilizar (por defecto, la salida actual; '' = ninguno)")
    ap.add_argument("--solo-readme", action="store_true",
                    help="solo regenera README.md desde el JSON y raw/resumen_corrida.json")
    args = ap.parse_args()
    if args.solo_readme:
        escribir_readme(json.loads((OUT_DIR / "resultados_ejecutivos.json").read_text(encoding="utf-8")),
                        json.loads((RAW / "resumen_corrida.json").read_text(encoding="utf-8")))
        return
    RAW.mkdir(parents=True, exist_ok=True)
    previos = nombres_previos_por_lista(args.nombres_previos)
    log(f"Nombres previos reutilizables: {len(previos)}")

    g, prov, cant, parr = cargar_geografia()
    log("Catálogo de juntas por cantón…")
    juntas = juntas_esperadas(cant)

    archivos, datos = {}, {}
    for dig, cfg in DIGNIDADES.items():
        a = ultimo_archivo(cfg["tipo"], args.refresh)
        archivos[dig] = a
        p = RAW / "resultados" / f"{a['acta_id']}.txt"
        log(f"{dig}: {a['nombre_archivo']}")
        documento(a["acta_id"], p)
        datos[dig] = leer_resultados(p)[1]

    # ¿Declara el portal resultados oficiales/proclamados? Hoy todos los archivos
    # vigentes son tipo "ESCRUTINIO" (resultados en vivo); se busca una marca explícita.
    oficial = any(MARCAS_OFICIAL.search(" ".join(str(a.get(k) or "") for k in ("tipo", "estado", "nombre_archivo")))
                  for a in archivos.values())

    cache_path = RAW / "nombres_ocr.json"
    nombres_cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}

    filas, anomalias, trazas, resumen, definicion = [], [], {}, {}, {}
    for dig in ("PREFECTO", "ALCALDE"):
        log(f"Agregando {dig} y leyendo nombres…")
        f, an, tr, circ, de = agregar(dig, datos[dig], prov, cant, nombres_cache, previos, juntas, oficial)
        definicion.update(de)
        cache_path.write_text(json.dumps(nombres_cache, ensure_ascii=False, indent=1), encoding="utf-8")
        filas += f
        anomalias += an
        trazas.update(tr)
        resumen[dig] = {"circunscripciones_en_archivo": len(circ),
                        "con_electo": len({(x["cod_provincia"], x["cod_canton"]) for x in f if x["electo"]}),
                        "con_filas": len({(x["cod_provincia"], x["cod_canton"]) for x in f}),
                        "definidas": len({(x["cod_provincia"], x["cod_canton"]) for x in f if x["definido"]})}

    # Cobertura de escrutinio (actas en archivo / juntas esperadas)
    esperadas_total = sum(len(v) for v in juntas.values())
    esperadas_sin_glp = sum(len(v) for k, v in juntas.items() if cant[k][0] != GALAPAGOS)
    esperadas_rural = sum(1 for v in juntas.values() for j in v if parr.get(j[0], ("", "", ""))[2] == "R")
    cobertura = {}
    for dig, esp in (("PREFECTO", esperadas_sin_glp), ("ALCALDE", esperadas_total), ("VOCAL_JUNTA", esperadas_rural)):
        n = len({r["COD_ACTA"] for r in datos[dig]})
        cobertura[dig] = {"actas_en_archivo": n, "juntas_esperadas": esp,
                          "pct": round(100 * n / esp, 2) if esp else None}

    # Vocales: solo cobertura (no hay votos por candidato en la fuente)
    vocal_parr = {(r["COD_PROVINCIA"], r["COD_CANTON"], r["COD_PARROQUIA"]) for r in datos["VOCAL_JUNTA"]}
    resumen["VOCAL_JUNTA"] = {"parroquias_con_datos": len(vocal_parr), "con_electos": 0,
                              "parroquias_rurales_catalogo": sum(1 for p in parr.values() if p[2] == "R")}

    pct = cobertura["ALCALDE"]["pct"] or 0.0
    estado = "oficial" if oficial else "provisional"
    out = OrderedDict([
        ("fuente", PORTAL),
        ("fecha_descarga", datetime.now(timezone.utc).isoformat(timespec="seconds")),
        ("escrutinio", OrderedDict([
            ("actas_pct", pct),
            ("estado", estado),
            ("nota", ("Corte de los archivos de resultados del CNE: "
                      + ", ".join(f"{d}={archivos[d]['nombre_archivo']}" for d in archivos)
                      + ". actas_pct = actas de ALCALDE en el archivo / JRV del catálogo (sin exterior). "
                      f"PREFECTO {cobertura['PREFECTO']['pct']}%, ALCALDE {cobertura['ALCALDE']['pct']}%, "
                      f"VOCALES {cobertura['VOCAL_JUNTA']['pct']}%. "
                      + ("El portal declara los resultados como oficiales/proclamados; definido=true en todas "
                         "las filas. " if oficial else
                         "El portal no declara los resultados como oficiales/proclamados: se publican en vivo "
                         "cada ~5 min. ")
                      + "definido (PREFECTO/ALCALDE): faltantes = max(0, actas_esperadas - actas_contadas); "
                      "definido si faltantes = 0 o si el margen entre 1.º y 2.º supera faltantes × el máximo "
                      "de votos válidos observado en una sola acta de la circunscripción; false si "
                      "actas_esperadas es null. Nombres de candidatos "
                      "leídos por OCR del texto impreso de un acta JRV por circunscripción (validado contra "
                      "el número de lista); organización no publicada en la fuente (se deja null); "
                      "VOCAL_JUNTA omitido: la fuente solo trae votos por organización."))])),
        ("posesion", None),
        ("filas", filas),
    ])
    (OUT_DIR / "resultados_ejecutivos.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    meta = {"archivos": {d: {k: archivos[d].get(k) for k in ("acta_id", "nombre_archivo", "certificada_en",
                                                             "sha256_document", "polygon_tx")}
                         for d in archivos},
            "oficial": oficial, "cobertura": cobertura, "resumen": resumen, "anomalias": anomalias,
            "fecha_descarga": out["fecha_descarga"], "definicion": definicion, "trazas_ocr": trazas}
    (RAW / "resumen_corrida.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    escribir_readme(out, meta)
    log(json.dumps({"cobertura": cobertura, "resumen": resumen, "n_anomalias": len(anomalias)},
                   ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
