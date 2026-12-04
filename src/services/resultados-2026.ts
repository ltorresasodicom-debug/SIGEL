// SIGEL — Resultados de las elecciones seccionales del 29-nov-2026 (CNE).
//
// Archivo propio de la pestaña de resultados (generado por
// scripts/build_autoridades_electas.py con la misma validación que las
// autoridades electas). Solo se descarga al abrir esa ruta.

/** [nombre, organización ("Lista N" si el CNE no publica el nombre), votos]. */
export type Candidato = [nombre: string, organizacion: string, votos: number];

export interface Circunscripcion {
  /** gad_id existente (cant-N / prov-N); null si SIGEL aún no modela ese GAD. */
  id: string | null;
  provincia: string;
  canton?: string;
  /** false = el escrutinio abierto aún puede cambiar al primer lugar. */
  definido: boolean | null;
  /** [actas contadas, actas esperadas], si la recolección los trae. */
  actas: [number, number | null] | null;
  /** De mayor a menor votación. */
  candidatos: Candidato[];
  nota?: string;
}

export interface Resultados2026Json {
  fuente: string;
  fecha_corte: string;
  escrutinio: { estado: string | null; actas_pct: number | null } | null;
  prefecturas: Circunscripcion[];
  alcaldias: Circunscripcion[];
}

/** Devuelve los resultados, o null si todavía no se han publicado. */
export async function cargarResultados2026(): Promise<Resultados2026Json | null> {
  const res = await fetch('/data/resultados-seccionales-2026.json');
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`No se pudieron cargar los resultados (HTTP ${res.status})`);
  return (await res.json()) as Resultados2026Json;
}
