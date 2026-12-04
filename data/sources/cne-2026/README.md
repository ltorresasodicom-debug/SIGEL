# CNE — Elecciones Seccionales 2026: resultados ejecutivos

Resultados de **PREFECTO** y **ALCALDE** de las elecciones seccionales del
29 de noviembre de 2026, tomados del portal oficial del CNE
<https://actas2027.cne.gob.ec/> ("Consulta Ciudadana de Actas").

- Archivo de datos: `resultados_ejecutivos.json` (contrato SIGEL).
- Recolector: `scripts/fetch_cne_2026.py` (re-ejecutable; caché cruda en
  `raw/`, ignorada por git porque pesa ~195 MB entre archivos de resultados y PDF).

## Estado del escrutinio y fecha de corte

| Dignidad | Actas en el archivo | JRV en el catálogo del CNE | % |
|---|---:|---:|---:|
| PREFECTO (sin Galápagos) | 40 077 | 40 895 | 98,00 |
| ALCALDE | 40 763 | 40 973 | **99,49** (`actas_pct`) |
| VOCALES JUNTA PARROQUIAL RURAL | 11 087 | 11 165 | 99,30 |

- **Estado: provisional.** El portal publica los archivos de resultados en vivo,
  cada ~5 minutos, y no declara proclamación ni resultados oficiales. Tampoco
  indica fecha de posesión (`posesion: null`).
- **Corte:** archivos `PREFECTO_Y_VICEPREFECTO_2026.12.03_22.40.01.txt`,
  `ALCALDE_2026.12.03_22.40.06.txt` y
  `VOCALES_DE_JUNTA_PARROQUIAL_RURAL_2026.12.03_22.35.51.txt` (hora de Ecuador;
  certificados el 2026-12-04 a las 03:40 UTC). Descarga: 2026-12-04T04:07 UTC.
- **Denominador:** son las JRV del catálogo `/catalogos/geografia?juntas=`
  (generado el 2026-10-27). En 18 provincias y 23 cantones el archivo trae
  1 a 19 actas **más** que las JRV del catálogo (probablemente juntas especiales
  añadidas después). Los porcentajes son, por tanto, aproximados.
- Con el 100 % de las actas del catálogo: 196 de 222 cantones (ALCALDE) y
  20 de 23 provincias (PREFECTO).

## Endpoints utilizados

El portal es una SPA Next.js. Su bundle (`/_next/static/chunks/*.js`) apunta a
un API JSON público:

| Endpoint | Uso |
|---|---|
| `GET https://d1kex206m88q6n.cloudfront.net/v1/archivos?limit=5&tipo=<DIGNIDAD>` | Último archivo de resultados por dignidad (`ALCALDE`, `PREFECTO_Y_VICEPREFECTO`, `VOCALES_DE_JUNTA_PARROQUIAL_RURAL`) |
| `GET …/v1/actas/{acta_id}/documento` | URL firmada en S3 (`cne-actas-ingest-election-day-e28-….s3.us-east-1.amazonaws.com`, válida 300 s) al `.txt` de resultados o al `.pdf` del acta JRV |
| `GET …/v1/actas?numero=<COD_ACTA>&pregunta=<DIGNIDAD>` | Localiza el PDF escaneado de un acta JRV |
| `GET …/v1/catalogos/geografia` | Catálogo territorial con códigos (provincia, cantón, parroquia, dignidad) |
| `GET …/v1/catalogos/geografia?juntas=<cod_canton>` | JRV esperadas por cantón (denominador de %) |

Cada archivo de resultados tiene una fila por acta × opción, en formato
pipe-separated:
`COD_DIGNIDAD|COD_PROVINCIA|COD_CANTON|COD_CIRCUNSCRIPCION|COD_PARROQUIA|COD_ZONA|NUM_JUNTA|SEX_JUNTA|COD_ACTA|NUM_PARTIDO|COD_CANDIDATO|NUM_SUF_ACTA|BLANCOS|NULOS|FIN_RESULTADO`.
Los votos del JSON son la suma de `FIN_RESULTADO` por candidato y
circunscripción. `pct_validos` se calcula sobre la suma de votos de todos los
candidatos, es decir, los válidos sin blancos ni nulos.

### Nombres de candidatos (OCR)

Los archivos de resultados **no** traen nombres de candidatos ni de
organizaciones; solo `COD_CANDIDATO` y `NUM_PARTIDO`. Los nombres se obtienen así:

1. Se toma un acta JRV completa de la circunscripción. Su número coincide con
   `COD_ACTA`; se comprobó con el acta 29778 de Antonio Ante, cuyos votos son
   idénticos.
2. Se rasteriza el PDF (`pdftoppm`) y se aplica OCR (`tesseract -l spa`) al
   **texto impreso** del nombre y del número de lista. El orden impreso coincide
   con el orden de filas del archivo.
3. Se valida cada lectura: el número de candidatos debe coincidir y los números
   de lista impresos deben coincidir con `NUM_PARTIDO` en al menos la mitad de
   los legibles. Si no valida, se prueba otra acta (hasta 25).
4. Se hace un consenso entre 3 lecturas validadas, ampliadas a 5 si algún nombre
   no tiene mayoría: gana la variante más frecuente y se recortan los tokens de
   borde con poco apoyo.

Resultado: 245 de 245 circunscripciones con nombres validados (229 con 3
lecturas, 15 con 5 y 1 con una sola). Las trazas por circunscripción (actas
usadas, listas validadas, variantes leídas) quedan en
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
| Cantones con alcalde electo | 221 | **222** (ver nota) |
| Parroquias rurales con vocales electos | 823 con datos de 825 en el catálogo | **0** (ver vacíos) |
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
   Haría falta leer los votos manuscritos de ~11 000 actas PDF; no se hizo.
   El archivo cubre 823 de las 825 parroquias rurales del catálogo.
2. **Carreras no definidas.** En 10 circunscripciones el margen entre primero y
   segundo es menor que una cota superior de los votos de las actas faltantes
   (JRV del catálogo aún no publicadas × votos medios por acta). En ellas
   `electo:true` indica solo quién lidera en este corte:
   - PREFECTO GUAYAS (8 635 de 9 476 actas; margen 164 405).
   - ALCALDE: ELOY ALFARO (Esmeraldas; 35 de 144 actas, margen 123),
     BALZAR (122/141), CRNL MARCELINO MARIDUEÑAS (30/33), DURÁN (563/564,
     margen 106), EL EMPALME (198/211), NOBOL (56/60), PEDRO CARBO (123/127),
     PLAYAS (128/133) y SANTA LUCÍA (93/103), todos en Guayas.
3. **Carreras muy cerradas** (diferencia menor a 100 votos, ya con todas o casi
   todas las actas): Chillanes (3 873 vs. 3 870), Sucúa (4 647 vs. 4 634),
   Pimampiro (3 355 vs. 3 340), Lago Agrio (23 503 vs. 23 418), entre otras.
   No hay empates exactos en el primer lugar.
4. **Calidad del OCR:** en 111 circunscripciones hubo variantes entre lecturas,
   casi siempre tildes o letras sueltas, resueltas por consenso. Nombre a
   revisar: **"NABORALVAREZ"** (Chone, lista 1-8-61-63, no electo), con
   probable espacio faltante ("NABOR ALVAREZ"); se deja como lo leyó el OCR.
   ALCALDE de MEJÍA se validó con una sola acta (9/9 listas coinciden).

## Reproducir

```bash
sudo apt-get install -y poppler-utils tesseract-ocr tesseract-ocr-spa
python3 scripts/fetch_cne_2026.py            # usa la caché de raw/
python3 scripts/fetch_cne_2026.py --refresh  # toma el corte más reciente
```

Los hosts `actas2027.cne.gob.ec`, `d1kex206m88q6n.cloudfront.net` y el bucket
S3 del CNE deben ser accesibles. Pausa de cortesía: 0,4 s entre requests.
