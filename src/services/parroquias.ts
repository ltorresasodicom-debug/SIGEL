// SIGEL — Directorio de juntas parroquiales rurales (seccionales 2026).
//
// Carga bajo demanda: un archivo pequeño por provincia, pedido solo desde la
// ficha de un cantón. Las parroquias no son GAD evaluables en SIGEL (no hay
// datos INGEL parroquiales): no entran a ranking, mapa ni contadores.
import { slugify } from '@/lib/normalize';
import type { AutoridadParroquial } from '@/types/sigel';

export interface ParroquiasProvinciaJson {
  fuente: string;
  fecha_corte: string;
  /** Presidentes electos por cantón, indexados por el gad_id existente (cant-N). */
  byCanton: Record<string, AutoridadParroquial[]>;
}

/** Ruta del archivo de una provincia; el slug coincide con build_autoridades_electas.py. */
export function rutaParroquias(provincia: string): string {
  return `/data/parroquias-2026/${slugify(provincia)}.json`;
}

/** Devuelve el directorio de la provincia, o null si aún no hay datos publicados. */
export async function cargarParroquias(provincia: string): Promise<ParroquiasProvinciaJson | null> {
  const res = await fetch(rutaParroquias(provincia));
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`No se pudo cargar parroquias de ${provincia} (HTTP ${res.status})`);
  return (await res.json()) as ParroquiasProvinciaJson;
}
