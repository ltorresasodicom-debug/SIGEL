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

Requisitos: Python 3.10+ (stdlib) y, solo para el paso de nombres, los
binarios `pdftoppm` (poppler-utils) y `tesseract` con idioma `spa`
(apt-get install poppler-utils tesseract-ocr tesseract-ocr-spa).

Uso:
  python3 scripts/fetch_cne_2026.py            # todo el flujo
  python3 scripts/fetch_cne_2026.py --refresh  # vuelve a pedir el listado de
                                               # archivos (nuevo corte)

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

def agregar(dig, rows, prov, cant, nombres_cache):
    """Agrega votos por circunscripción y candidato; asigna nombres por OCR."""
    nivel_canton = dig == "ALCALDE"
    circ = OrderedDict()
    for r in rows:
        key = (r["COD_PROVINCIA"], r["COD_CANTON"] if nivel_canton else None)
        c = circ.setdefault(key, {"actas": OrderedDict(), "votos": Counter(), "partido": {}})
        c["actas"].setdefault(r["COD_ACTA"], []).append(r)
        c["votos"][r["COD_CANDIDATO"]] += int(r["FIN_RESULTADO"] or 0)
        c["partido"][r["COD_CANDIDATO"]] = r["NUM_PARTIDO"]
    filas, anomalias, trazas = [], [], {}
    for (cp, cc), c in sorted(circ.items(), key=lambda x: (int(x[0][0]), int(x[0][1] or 0))):
        etiqueta = prov.get(cp, cp) + (f" / {cant.get(cc, (None, cc))[1]}" if cc else "")
        candidatos = set(c["votos"])
        completas = [(k, v) for k, v in c["actas"].items() if {x["COD_CANDIDATO"] for x in v} == candidatos]
        # actas con más votos primero: mejor legibilidad estadística no aplica,
        # usamos orden por COD_ACTA (determinista).
        completas.sort(key=lambda kv: int(kv[0]))
        ck = f"{dig}|{cp}|{cc}"
        if ck in nombres_cache:
            nombres, traza = nombres_cache[ck]["nombres"], nombres_cache[ck]["traza"]
            intentos = []
        else:
            nombres, traza, intentos = nombres_circunscripcion(dig, ck, completas)
            if nombres:
                nombres_cache[ck] = {"nombres": nombres, "traza": traza}
        if not nombres:
            anomalias.append(f"{dig} {etiqueta}: sin nombres validados por OCR; circunscripción omitida. "
                             + "; ".join(intentos))
            continue
        trazas[ck] = traza
        validos = sum(c["votos"].values())
        orden = sorted(c["votos"].items(), key=lambda kv: (-kv[1], kv[0]))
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
            })
    return filas, anomalias, trazas, circ


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--refresh", action="store_true", help="pedir el listado de archivos más reciente")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    for b in ("tesseract", "pdftoppm", "pdfinfo"):
        if not shutil.which(b):
            sys.exit(f"Falta el binario '{b}' (ver docstring).")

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

    cache_path = RAW / "nombres_ocr.json"
    nombres_cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}

    filas, anomalias, trazas, resumen = [], [], {}, {}
    for dig in ("PREFECTO", "ALCALDE"):
        log(f"Agregando {dig} y leyendo nombres…")
        f, an, tr, circ = agregar(dig, datos[dig], prov, cant, nombres_cache)
        cache_path.write_text(json.dumps(nombres_cache, ensure_ascii=False, indent=1), encoding="utf-8")
        filas += f
        anomalias += an
        trazas.update(tr)
        resumen[dig] = {"circunscripciones_en_archivo": len(circ),
                        "con_electo": len({(x["cod_provincia"], x["cod_canton"]) for x in f if x["electo"]}),
                        "con_filas": len({(x["cod_provincia"], x["cod_canton"]) for x in f})}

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
    estado = "provisional"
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
                      f"VOCALES {cobertura['VOCAL_JUNTA']['pct']}%. El portal no declara los resultados "
                      "como oficiales/proclamados: se publican en vivo cada ~5 min. Nombres de candidatos "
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
            "cobertura": cobertura, "resumen": resumen, "anomalias": anomalias,
            "trazas_ocr": trazas}
    (RAW / "resumen_corrida.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    log(json.dumps({"cobertura": cobertura, "resumen": resumen, "n_anomalias": len(anomalias)},
                   ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
