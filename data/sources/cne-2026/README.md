# CNE — Elecciones Seccionales 2026: resultados ejecutivos

Resultados de **PREFECTO** y **ALCALDE** de las elecciones seccionales del
29 de noviembre de 2026, tomados del portal oficial del CNE
<https://actas2027.cne.gob.ec/> ("Consulta Ciudadana de Actas").

- Archivo de datos: `resultados_ejecutivos.json` (contrato SIGEL).
- Recolector: `scripts/fetch_cne_2026.py` (re-ejecutable; caché cruda en
  `raw/`, ignorada por git por su tamaño: archivos de resultados y PDF).
- Este README lo **genera el recolector** desde los datos
  (`python3 scripts/fetch_cne_2026.py --solo-readme`); no se edita a mano.

## Estado del escrutinio y fecha de corte

| Dignidad | Actas en el archivo | JRV en el catálogo del CNE | % |
|---|---:|---:|---:|
| PREFECTO (sin Galápagos) | 40 094 | 40 895 | 98,04 |
| ALCALDE | 40 779 | 40 973 | **99,53** (`actas_pct`) |
| VOCALES JUNTA PARROQUIAL RURAL | 11 106 | 11 165 | 99,47 |

- **Estado: provisional.** El portal publica los archivos de resultados en vivo,
  cada ~5 minutos (todos los archivos vigentes son de tipo `ESCRUTINIO`), y no
  declara proclamación ni resultados oficiales. Tampoco indica fecha de
  posesión (`posesion: null`).
- **Corte:** archivos `PREFECTO_Y_VICEPREFECTO_2026.12.04_06.55.01.txt`, `ALCALDE_2026.12.04_06.55.06.txt` y `VOCALES_DE_JUNTA_PARROQUIAL_RURAL_2026.12.04_06.55.51.txt` (hora de Ecuador en el
  nombre; certificados hasta el 2026-12-04 a las 11:56 UTC). Descarga: 2026-12-04T11:57:23+00:00.
- **Denominador:** son las JRV del catálogo `/catalogos/geografia?juntas=`.
  En 18 provincias y 24 cantones el archivo trae **más** actas que las
  JRV del catálogo (probablemente juntas especiales añadidas después). Los
  porcentajes son, por tanto, aproximados.
- Con el 100 % de las actas del catálogo: 198 de 222 cantones (ALCALDE) y
  20 de 23 provincias (PREFECTO).

## Carreras definidas (`definido`)

Cada fila de PREFECTO y ALCALDE lleva tres campos, con el mismo valor para toda
su circunscripción:

- `actas_contadas`: actas de la circunscripción presentes en el archivo de resultados.
- `actas_esperadas`: JRV del catálogo `/catalogos/geografia?juntas=` (null si el
  catálogo no trae la circunscripción).
- `definido`: regla **conservadora**, sin estimaciones:
  - `faltantes = max(0, actas_esperadas − actas_contadas)`;
  - `cota = faltantes × máximo de votos válidos (suma de votos de candidatos)
    observado en una sola acta de la circunscripción`;
  - `definido = faltantes == 0 o margen(1.º − 2.º) > cota`;
  - `actas_esperadas` null → `false`;
  - si el portal declara resultados oficiales/proclamados (un archivo vigente cuyo
    tipo, estado o nombre contenga OFICIAL, PROCLAM o DEFINITIV),
    `escrutinio.estado = "oficial"` y `definido: true` en todas las filas.

Límite de la regla: cuando el archivo ya trae tantas o más actas que el catálogo,
`faltantes` es 0 aunque pudieran existir juntas no catalogadas.

Definidas: **22 de 23** prefecturas y **213 de 222** alcaldías.

### Carreras NO definidas (10)

En ellas `electo: true` indica solo quién lidera en este corte.

| Dignidad | Circunscripción | Actas contadas / esperadas | Faltantes | Margen 1.º−2.º | Cota (faltantes × máx. por acta) |
|---|---|---:|---:|---:|---:|
| PREFECTO | GUAYAS | 8 650 / 9 476 | 826 | 165 238 | 257 712 (826 × 312) |
| ALCALDE | ELOY ALFARO (Esmeraldas) | 35 / 144 | 109 | 123 | 30 520 (109 × 280) |
| ALCALDE | COLIMES (Guayas) | 62 / 64 | 2 | 561 | 602 (2 × 301) |
| ALCALDE | EL EMPALME (Guayas) | 198 / 211 | 13 | 1 311 | 3 510 (13 × 270) |
| ALCALDE | BALZAR (Guayas) | 122 / 141 | 19 | 2 287 | 5 377 (19 × 283) |
| ALCALDE | PEDRO CARBO (Guayas) | 123 / 127 | 4 | 374 | 1 204 (4 × 301) |
| ALCALDE | PLAYAS (Guayas) | 128 / 133 | 5 | 792 | 1 525 (5 × 305) |
| ALCALDE | DURAN (Guayas) | 563 / 564 | 1 | 106 | 283 (1 × 283) |
| ALCALDE | CRNL MARCELINO MARIDUENAS (Guayas) | 30 / 33 | 3 | 358 | 840 (3 × 280) |
| ALCALDE | NOBOL / PIEDRAHITA (Guayas) | 56 / 60 | 4 | 1 103 | 1 240 (4 × 310) |

## Endpoints utilizados

El portal es una SPA Next.js. Su bundle (`/_next/static/chunks/*.js`) apunta a
un API JSON público:

| Endpoint | Uso |
|---|---|
| `GET https://d1kex206m88q6n.cloudfront.net/v1/archivos?limit=5&tipo=<DIGNIDAD>` | Último archivo de resultados por dignidad (`ALCALDE`, `PREFECTO_Y_VICEPREFECTO`, `VOCALES_DE_JUNTA_PARROQUIAL_RURAL`) |
| `GET …/v1/actas/{acta_id}/documento` | URL firmada en S3 (válida 300 s) al `.txt` de resultados o al `.pdf` del acta JRV |
| `GET …/v1/actas?numero=<COD_ACTA>&pregunta=<DIGNIDAD>` | Localiza el PDF escaneado de un acta JRV |
| `GET …/v1/catalogos/geografia` | Catálogo territorial con códigos (provincia, cantón, parroquia, dignidad) |
| `GET …/v1/catalogos/geografia?juntas=<cod_canton>` | JRV esperadas por cantón (denominador de % y `actas_esperadas`) |

Cada archivo de resultados tiene una fila por acta × opción, en formato
pipe-separated:
`COD_DIGNIDAD|COD_PROVINCIA|COD_CANTON|COD_CIRCUNSCRIPCION|COD_PARROQUIA|COD_ZONA|NUM_JUNTA|SEX_JUNTA|COD_ACTA|NUM_PARTIDO|COD_CANDIDATO|NUM_SUF_ACTA|BLANCOS|NULOS|FIN_RESULTADO`.
Los votos del JSON son la suma de `FIN_RESULTADO` por candidato y
circunscripción. `pct_validos` se calcula sobre la suma de votos de todos los
candidatos, es decir, los válidos sin blancos ni nulos.

### Nombres de candidatos (OCR)

Los archivos de resultados **no** traen nombres de candidatos ni de
organizaciones; solo `COD_CANDIDATO` y `NUM_PARTIDO`. Los nombres se obtienen así:

1. Se toma un acta JRV completa de la circunscripción, cuyo número coincide con
   `COD_ACTA`.
2. Se rasteriza el PDF (`pdftoppm`) y se aplica OCR (`tesseract -l spa`) al
   **texto impreso** del nombre y del número de lista. El orden impreso coincide
   con el orden de filas del archivo.
3. Se valida cada lectura: el número de candidatos debe coincidir y los números
   de lista impresos deben coincidir con `NUM_PARTIDO` en al menos la mitad de
   los legibles. Si no valida, se prueba otra acta (hasta 25).
4. Se hace un consenso entre 3 lecturas validadas, ampliadas a 5 si algún nombre
   no tiene mayoría: gana la variante más frecuente y se recortan los tokens de
   borde con poco apoyo.

**Reutilización entre cortes:** antes de hacer OCR, el recolector reutiliza los
nombres ya validados del JSON anterior, emparejando por
(`dignidad`, `cod_provincia`, `cod_canton`, `lista`); solo hace OCR para listas
sin nombre previo. En este corte: 245 circunscripciones con todos los nombres
reutilizados y 0 con lectura OCR. Las trazas quedan en
`raw/resumen_corrida.json` y `raw/nombres_ocr.json`.

### Campos con valores fijos

- `organizacion`: **null.** El portal no publica nombres ni siglas de
  organizaciones. `lista` lleva el número (o los números, en alianzas) impreso
  en el acta, por ejemplo `"2-12-20"`, derivado de `NUM_PARTIDO`.
- `binomio`: **null.** El acta de PREFECTO solo imprime el nombre de la o del
  prefecto, no el del binomio viceprefecto.
- `cod_parroquia` / `parroquia`: null para PREFECTO y ALCALDE.

## Conteos

| | Esperado | Obtenido |
|---|---:|---:|
| Provincias con prefecto electo | 23 (Galápagos no tiene prefectura) | **23** |
| — de ellas, con carrera definida | — | **22** |
| Cantones con alcalde electo | 221 | **222** (ver nota) |
| — de ellos, con carrera definida | — | **213** |
| Parroquias rurales con vocales electos | 824 con datos de 825 en el catálogo | **0** (ver vacíos) |
| Filas en `filas` | — | 1 443 (144 PREFECTO, 1 299 ALCALDE; 245 `electo:true`) |

**Nota sobre 222 cantones:** el catálogo del CNE y el archivo de ALCALDE
incluyen **SEVILLA DON BOSCO** (Morona Santiago, código 927), cantón posterior
al listado de 221 que usa SIGEL. Además, la grafía del CNE difiere en
"GRAL.A.ELIZALDE" y "YAGUACHI" (en SIGEL: Gral. A. Erizalde / Yahuachi). Los
nombres territoriales se conservan tal como los publica el CNE.

## Vacíos y anomalías

1. **VOCAL_JUNTA: sin filas.** El archivo
   `VOCALES_DE_JUNTA_PARROQUIAL_RURAL_*.txt` solo trae votos **por
   organización** (`COD_PARTIDO`), no por candidato. Por eso no se puede
   identificar con datos oficiales estructurados a los vocales electos ni al más
   votado (presidente de junta). Tampoco se estima por reparto de escaños.
   El archivo cubre 824 de las 825 parroquias rurales del catálogo.
2. **Carreras definidas pero muy cerradas** (margen menor a 100 votos): CHILLANES (Bolivar) (3 873 vs. 3 870); SUCUA (Morona Santiago) (4 647 vs. 4 634); PIMAMPIRO (Imbabura) (3 355 vs. 3 340); PINDAL (Loja) (2 117 vs. 2 094); ISABELA (Galapagos) (1 029 vs. 989); SANTA ISABEL (Azuay) (4 550 vs. 4 509); EL CHACO (Napo) (1 717 vs. 1 674); SEVILLA DE ORO (Azuay) (1 347 vs. 1 292); BOLIVAR (Carchi) (4 749 vs. 4 689); SEVILLA DON BOSCO (Morona Santiago) (4 222 vs. 4 158); PABLO SEXTO (Morona Santiago) (533 vs. 466); COLTA (Chimborazo) (5 936 vs. 5 863); AGUARICO (Orellana) (1 182 vs. 1 100); LAGO AGRIO (Sucumbios) (23 503 vs. 23 418); PUCARA (Azuay) (2 284 vs. 2 197); CHORDELEG (Azuay) (2 474 vs. 2 378).
3. **Empates en el primer lugar:** 0.
4. **Calidad del OCR:** nombre a revisar **"NABORALVAREZ"** (Chone), con
   probable espacio faltante ("NABOR ALVAREZ"); se deja como lo leyó el OCR.

## Reproducir

```bash
sudo apt-get install -y poppler-utils tesseract-ocr tesseract-ocr-spa  # solo si hace falta OCR
python3 scripts/fetch_cne_2026.py               # usa la caché de raw/
python3 scripts/fetch_cne_2026.py --refresh     # toma el corte más reciente
python3 scripts/fetch_cne_2026.py --solo-readme # regenera solo este README
```

Los hosts `actas2027.cne.gob.ec`, `d1kex206m88q6n.cloudfront.net` y el bucket
S3 del CNE deben ser accesibles. Pausa de cortesía: 0,4 s entre requests.
