// SIGEL — Formato numérico único de la app: es-EC (coma decimal, punto de miles).
//
// Todo número visible para el usuario pasa por aquí. NO usar en valores de CSS
// (p. ej. `width: ${pct}%`) ni en cálculos: esos necesitan punto decimal.

const LOCALE = 'es-EC';
const cache = new Map<string, Intl.NumberFormat>();

function formateador(decimales: number, estilo: 'decimal' | 'percent'): Intl.NumberFormat {
  const clave = `${estilo}:${decimales}`;
  let f = cache.get(clave);
  if (!f) {
    f = new Intl.NumberFormat(LOCALE, {
      style: estilo,
      minimumFractionDigits: decimales,
      maximumFractionDigits: decimales,
    });
    cache.set(clave, f);
  }
  return f;
}

/** Número con decimales fijos: fmtNumero(126162) → "126.162"; fmtNumero(72.34, 1) → "72,3". */
export function fmtNumero(valor: number, decimales = 0): string {
  return formateador(decimales, 'decimal').format(valor);
}

/** Puntaje o índice con un decimal (INGEL, IRI, dimensiones): 72.34 → "72,3". */
export function fmtPuntaje(valor: number): string {
  return fmtNumero(valor, 1);
}

/**
 * Porcentaje a partir de una FRACCIÓN 0–1: fmtPct(0.399) → "39,9%";
 * fmtPct(0.25, 0) → "25%". Para valores en escala 0–100, dividir entre 100.
 */
export function fmtPct(fraccion: number, decimales = 1): string {
  return formateador(decimales, 'percent').format(fraccion);
}

const usd = new Intl.NumberFormat(LOCALE, {
  style: 'currency',
  currency: 'USD',
  maximumFractionDigits: 0,
});

/** Monto en dólares sin centavos: 1234567 → "$1.234.567". */
export function fmtUsd(valor: number): string {
  return usd.format(valor);
}
