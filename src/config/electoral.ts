// SIGEL — Calendario electoral central: única fuente de fechas y periodos.
//
// Las autoridades en funciones vienen de public/data/electoral.json
// (seccionales 2023, periodo 2023–2027) y ese archivo NO se modifica: sus
// índices son los IDs cant-N / prov-N de los que dependen Supabase, los seeds
// y las URLs. Las electas el 29-nov-2026 llegan aparte
// (public/data/autoridades-electas-2026.json) y se acoplan en sigel-data.ts.

export const ELECCION_SECCIONAL = {
  anioAnterior: 2023,
  anioNueva: 2026,
  fecha: '2026-11-29',
  /**
   * Posesión de las autoridades electas: única fuente de esta fecha en la app.
   * Confirmar con el CNE; build_autoridades_electas.py avisa si el portal
   * publica otra.
   */
  posesion: '2027-05-14',
  periodoActual: '2023–2027',
  periodoElecto: '2027–2031',
} as const;

/** Medianoche de Ecuador continental (UTC−5) del día ISO indicado. */
function inicioDiaEcuador(fechaIso: string): Date {
  return new Date(`${fechaIso}T00:00:00-05:00`);
}

/** True si en `hoy` las autoridades electas ya asumieron funciones. */
export function yaAsumieron(
  posesionIso: string = ELECCION_SECCIONAL.posesion,
  hoy: Date = new Date(),
): boolean {
  return hoy.getTime() >= inicioDiaEcuador(posesionIso).getTime();
}

/** Fecha de posesión legible en español, p. ej. "14 de mayo de 2027". */
export function fechaPosesionLegible(posesionIso: string = ELECCION_SECCIONAL.posesion): string {
  return inicioDiaEcuador(posesionIso).toLocaleDateString('es-EC', {
    day: 'numeric',
    month: 'long',
    year: 'numeric',
    timeZone: 'America/Guayaquil',
  });
}
