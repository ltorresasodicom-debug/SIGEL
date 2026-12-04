#!/usr/bin/env python3
"""Genera las autoridades electas de las seccionales del 29-nov-2026 para SIGEL.

Entrada (contrato de la recolección, ver data/sources/cne-2026/README.md):
  data/sources/cne-2026/resultados_ejecutivos.json
Salidas:
  public/data/autoridades-electas-2026.json   prefecturas + alcaldías por gad_id
  public/data/parroquias-2026/<slug>.json     presidentes de junta por cantón,
                                              un archivo por provincia (carga
                                              bajo demanda desde la ficha)

NO modifica public/data/electoral.json: sus índices son los IDs cant-N/prov-N
de los que dependen Supabase, los seeds, las URLs y el localStorage. El
emparejamiento reutiliza los matchers de fetch_dpe.py (misma tabla de alias).

Valida ANTES de escribir: 23/23 prefecturas, 221/221 alcaldías, un electo por
circunscripción y ninguna colisión (dos circunscripciones → mismo GAD). Con
escrutinio provisional exige `definido` por carrera: las abiertas se publican
como "lidera", nunca como electas. Cantones del CNE que SIGEL aún no modela
(CANTONES_FUERA_DE_SIGEL) se omiten y se reportan. Si algo falla, aborta sin
tocar archivos (usa --parcial para publicar lo que cuadre).

Sin nombre de organización en la fuente, `partido` muestra "Lista N".

Uso:
  python scripts/build_autoridades_electas.py [--entrada RUTA] [--salida-dir DIR] [--parcial]
"""
import argparse
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_dpe import (  # noqa: E402
    ELECTORAL_JSON,
    ROOT,
    cargar_indice_electoral,
    cargar_indice_provincial,
    match_canton_nombre,
    match_provincia_nombre,
    norm,
)

ENTRADA = ROOT / "data" / "sources" / "cne-2026" / "resultados_ejecutivos.json"
SALIDA_DIR = ROOT / "public" / "data"
# Debe coincidir con ELECCION_SECCIONAL.posesion en src/config/electoral.ts.
POSESION_APP = "2027-05-14"
CONECTORES = {"de", "del", "la", "las", "los", "y", "el", "en"}
# Cantones que el CNE ya incluye pero SIGEL todavía no modela como GAD
# (clave: (provincia, cantón) normalizados). Se omiten y se reportan; sumarlos
# es una tarea aparte (geometría, códigos INEC, fila en public.gads).
CANTONES_FUERA_DE_SIGEL = {
    ("morona santiago", "sevilla don bosco"): "cantón creado después del listado de 221 de SIGEL",
}


def slugify(texto: str) -> str:
    """Igual que slugify() de src/lib/normalize.ts (el front arma la misma ruta)."""
    s = unicodedata.normalize("NFD", texto or "")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").lower()
    s = re.sub(r"[^a-z0-9]+", "-", " ".join(s.split()))
    return s.strip("-")


def titulo(texto: str) -> str:
    """'SAN JOSÉ DE MINAS' → 'San José de Minas' (conserva tildes)."""
    palabras = (texto or "").strip().lower().split()
    return " ".join(
        p if (i > 0 and p in CONECTORES) else p[:1].upper() + p[1:]
        for i, p in enumerate(palabras)
    )


def organizacion(fila: dict) -> str:
    """Nombre de la organización; si el CNE no lo publica, 'Lista N' (exacto y verificable)."""
    nombre = (fila.get("organizacion") or "").strip()
    if nombre:
        return nombre
    lista = str(fila.get("lista") or "").strip()
    return f"Lista {lista}" if lista else ""


def candidatos(filas: list[dict]) -> list[list]:
    """[[nombre, organización, votos], …] de mayor a menor votación (para la pestaña de resultados)."""
    orden = sorted(filas, key=lambda f: -int(f.get("votos") or 0))
    return [[titulo(f["candidato"]), organizacion(f), int(f.get("votos") or 0)] for f in orden]


def actas(filas: list[dict]) -> list | None:
    """[contadas, esperadas] de la circunscripción, si la recolección los trae."""
    f = filas[0]
    if f.get("actas_contadas") is None:
        return None
    return [f.get("actas_contadas"), f.get("actas_esperadas")]


def ganador(filas: list[dict]) -> tuple[dict | None, float | None, str]:
    """(fila electa, fracción de votos válidos, problema). Exige exactamente un electo."""
    electos = [f for f in filas if f.get("electo")]
    if len(electos) != 1:
        return None, None, f"{len(electos)} electos marcados"
    g = electos[0]
    total = sum(int(f.get("votos") or 0) for f in filas)
    if total > 0 and g.get("votos") is not None:
        return g, round(int(g["votos"]) / total, 4), ""
    pct = g.get("pct_validos")
    if pct is None:
        return g, None, ""
    return g, round(pct / 100 if pct > 1 else pct, 4), ""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--entrada", type=Path, default=ENTRADA)
    ap.add_argument("--salida-dir", type=Path, default=SALIDA_DIR)
    ap.add_argument("--parcial", action="store_true", help="publica aunque falten circunscripciones")
    args = ap.parse_args()

    if not args.entrada.exists():
        print(f"Falta {args.entrada}. La genera la recolección del CNE (scripts/fetch_cne_2026.py).", file=sys.stderr)
        return 1
    fuente = json.loads(args.entrada.read_text(encoding="utf-8"))
    electoral = json.loads(ELECTORAL_JSON.read_text(encoding="utf-8"))
    idx_cant, idx_prov = cargar_indice_electoral(), cargar_indice_provincial()
    cantones, provincias = electoral["cantones"], electoral["provincias"]

    # Provincia del CNE → grafía de electoral.json (incluye Galápagos, que no tiene prov-N).
    prov_electoral = {norm(c["provincia"]): c["provincia"] for c in cantones}

    def resolver_provincia(nombre: str) -> str | None:
        pid = match_provincia_nombre(nombre, idx_prov)
        if pid:
            return provincias[int(pid.split("-")[1])]["provincia"]
        return prov_electoral.get(norm(nombre))

    grupos: dict[str, dict[tuple, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for f in fuente.get("filas", []):
        clave = (f.get("provincia"), f.get("canton"), f.get("parroquia"))
        grupos[f.get("dignidad")][clave].append(f)

    problemas: list[str] = []
    omitidos: list[str] = []
    abiertas: list[str] = []
    by_gad: dict[str, dict] = {}
    origen: dict[str, tuple] = {}
    oficial = (fuente.get("escrutinio") or {}).get("estado") == "oficial"
    # Detalle por circunscripción para la pestaña "Resultados elecciones seccionales 2026".
    resultados: dict[str, list[dict]] = {"prefecturas": [], "alcaldias": []}

    def definido(g: dict, etiqueta: str) -> bool | None:
        """Con resultados oficiales todo está definido; si son provisionales, el
        dato es obligatorio: nunca se presenta como electo a quien solo lidera."""
        if oficial:
            return True
        valor = g.get("definido")
        if valor is None:
            problemas.append(f"{etiqueta}: falta 'definido' en datos provisionales")
        elif not valor:
            abiertas.append(etiqueta)
        return valor

    def asignar(gid: str, clave: tuple, registro: dict) -> None:
        if gid in by_gad:
            problemas.append(f"colisión: {clave} y {origen[gid]} → {gid}")
            return
        by_gad[gid], origen[gid] = registro, clave

    for clave, filas in grupos["PREFECTO"].items():
        g, pct, err = ganador(filas)
        pid = match_provincia_nombre(clave[0] or "", idx_prov)
        if err or not pid:
            problemas.append(f"PREFECTO {clave[0]}: {err or 'provincia sin match'}")
            continue
        asignar(pid, clave, {
            "autoridad": titulo(g["candidato"]),
            "vice": titulo(g["binomio"]) if g.get("binomio") else None,
            "partido": organizacion(g),
            "cargo": "PREFECTO",
            "votosPct": pct,
            "definido": definido(g, f"PREFECTO {clave[0]}"),
        })
        resultados["prefecturas"].append({
            "id": pid,
            "provincia": provincias[int(pid.split("-")[1])]["provincia"],
            "definido": by_gad[pid]["definido"] if pid in by_gad else None,
            "actas": actas(filas),
            "candidatos": candidatos(filas),
        })

    for clave, filas in grupos["ALCALDE"].items():
        motivo = CANTONES_FUERA_DE_SIGEL.get((norm(clave[0] or ""), norm(clave[1] or "")))
        if motivo:
            omitidos.append(f"ALCALDE {clave[1]} ({clave[0]}): {motivo}")
            # Sin GAD en SIGEL, pero su resultado sí se muestra en la pestaña.
            electo = next((f for f in filas if f.get("electo")), filas[0])
            resultados["alcaldias"].append({
                "id": None,
                "provincia": resolver_provincia(clave[0] or "") or titulo(clave[0] or ""),
                "canton": titulo(clave[1] or ""),
                "definido": True if oficial else electo.get("definido"),
                "actas": actas(filas),
                "candidatos": candidatos(filas),
                "nota": motivo,
            })
            continue
        g, pct, err = ganador(filas)
        prov = resolver_provincia(clave[0] or "")
        cid = match_canton_nombre(clave[1] or "", idx_cant, prov or "") if prov else ""
        if err or not cid:
            problemas.append(f"ALCALDE {clave[1]} ({clave[0]}): {err or 'cantón sin match'}")
            continue
        asignar(cid, clave, {
            "autoridad": titulo(g["candidato"]),
            "partido": organizacion(g),
            "cargo": "ALCALDE",
            "votosPct": pct,
            "definido": definido(g, f"ALCALDE {clave[1]} ({clave[0]})"),
        })
        sigel = cantones[int(cid.split("-")[1])]
        resultados["alcaldias"].append({
            "id": cid,
            "provincia": sigel["provincia"],
            "canton": sigel["canton"],
            "definido": by_gad[cid]["definido"] if cid in by_gad else None,
            "actas": actas(filas),
            "candidatos": candidatos(filas),
        })

    # Presidente de junta = vocal electo más votado de la parroquia.
    parroquias: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    n_juntas = 0
    for clave, filas in grupos["VOCAL_JUNTA"].items():
        prov = resolver_provincia(clave[0] or "")
        cid = match_canton_nombre(clave[1] or "", idx_cant, prov or "") if prov else ""
        electos = sorted((f for f in filas if f.get("electo")), key=lambda f: -int(f.get("votos") or 0))
        if not cid or not electos:
            problemas.append(f"JUNTA {clave[2]} ({clave[1]}, {clave[0]}): {'sin electos' if cid else 'cantón sin match'}")
            continue
        if len(electos) > 1 and int(electos[0].get("votos") or 0) == int(electos[1].get("votos") or 0):
            problemas.append(f"JUNTA {clave[2]} ({clave[1]}): empate en el primer lugar")
            continue
        p = electos[0]
        prov_slug = slugify(cantones[int(cid.split("-")[1])]["provincia"])
        parroquias[prov_slug][cid].append({
            "parroquia": titulo(clave[2]),
            "presidente": titulo(p["candidato"]),
            "partido": organizacion(p),
        })
        n_juntas += 1

    faltan_prov = [f"prov-{i}" for i in range(len(provincias)) if f"prov-{i}" not in by_gad]
    faltan_cant = [f"cant-{i}" for i in range(len(cantones)) if f"cant-{i}" not in by_gad]
    if faltan_prov:
        problemas.append(f"prefecturas sin electo: {faltan_prov}")
    if faltan_cant:
        problemas.append(f"alcaldías sin electo ({len(faltan_cant)}): {faltan_cant[:12]}")

    n_pref = sum(1 for k in by_gad if k.startswith("prov-"))
    n_alc = sum(1 for k in by_gad if k.startswith("cant-"))
    print(f"Prefecturas {n_pref}/{len(provincias)} · Alcaldías {n_alc}/{len(cantones)} · "
          f"Juntas parroquiales {n_juntas} en {len(parroquias)} provincias")
    for o in omitidos:
        print(f"· omitido: {o}")
    if abiertas:
        print(f"· {len(abiertas)} carrera(s) por definir (se publican como 'lidera'): {abiertas}")
    posesion_cne = fuente.get("posesion")
    if posesion_cne and posesion_cne != POSESION_APP:
        print(f"⚠ El CNE indica posesión {posesion_cne}; actualizar src/config/electoral.ts "
              f"(hoy {POSESION_APP}) y POSESION_APP aquí.", file=sys.stderr)
    if problemas:
        print(f"✗ {len(problemas)} problema(s):", file=sys.stderr)
        for p in problemas:
            print(f"  - {p}", file=sys.stderr)
        if not args.parcial:
            print("Nada escrito. Corrige la fuente o usa --parcial.", file=sys.stderr)
            return 2

    esc = fuente.get("escrutinio") or {}
    meta = {
        "fuente": f"CNE — {fuente.get('fuente', '')}".strip(" —"),
        "fecha_corte": fuente.get("fecha_descarga", ""),
        # Solo lo que consume la app; el detalle completo queda en data/sources/.
        "escrutinio": {"estado": esc.get("estado"), "actas_pct": esc.get("actas_pct")},
    }
    orden = lambda k: (0 if k.startswith("prov") else 1, int(k.split("-")[1]))  # noqa: E731
    salida = args.salida_dir
    salida.mkdir(parents=True, exist_ok=True)
    (salida / "autoridades-electas-2026.json").write_text(
        json.dumps({**meta, "parroquias": n_juntas > 0,
                    "byGadId": {k: by_gad[k] for k in sorted(by_gad, key=orden)}},
                   ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    # Pestaña de resultados: archivo propio, solo se descarga al abrir esa ruta.
    resultados["prefecturas"].sort(key=lambda r: norm(r["provincia"]))
    resultados["alcaldias"].sort(key=lambda r: (norm(r["provincia"]), norm(r["canton"])))
    (salida / "resultados-seccionales-2026.json").write_text(
        json.dumps({**meta, **resultados}, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    dir_parr = salida / "parroquias-2026"
    for viejo in dir_parr.glob("*.json"):  # directorio 100 % generado
        viejo.unlink()
    if parroquias:
        dir_parr.mkdir(exist_ok=True)
    for slug, por_canton in parroquias.items():
        cuerpo = {k: sorted(v, key=lambda j: norm(j["parroquia"]))
                  for k, v in sorted(por_canton.items(), key=lambda kv: orden(kv[0]))}
        (dir_parr / f"{slug}.json").write_text(
            json.dumps({**meta, "byCanton": cuerpo}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"✓ {salida / 'autoridades-electas-2026.json'} · {dir_parr}/ ({len(parroquias)} archivos)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
