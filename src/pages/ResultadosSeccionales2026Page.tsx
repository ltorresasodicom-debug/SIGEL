// SIGEL — Pestaña "Resultados elecciones seccionales 2026".
//
// Muestra los resultados (provisionales u oficiales) del CNE para prefecturas
// y alcaldías. Usa un archivo propio y liviano (resultados-seccionales-2026.json)
// y NO carga el dataset principal de SIGEL ni el geojson del mapa.
import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Card, DataBoundary, ProgressBar, Stat } from '@/components/ui';
import { filterByQuery } from '@/lib/fuzzy';
import { normalize } from '@/lib/normalize';
import { fechaPosesionLegible } from '@/config/electoral';
import { useResultados2026 } from '@/hooks/useResultados2026';
import type { Circunscripcion, Resultados2026Json } from '@/services/resultados-2026';

type Dignidad = 'alcaldias' | 'prefecturas';

const fmtNum = new Intl.NumberFormat('es-EC');
const fmtPct = new Intl.NumberFormat('es-EC', {
  style: 'percent',
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});
/** Puntos porcentuales (ventaja entre el 1.º y el 2.º). */
const fmtPts = new Intl.NumberFormat('es-EC', {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});
const fmtFecha = new Intl.DateTimeFormat('es-EC', {
  day: 'numeric',
  month: 'long',
  year: 'numeric',
  timeZone: 'America/Guayaquil',
});

const CONTROL_CLS =
  'rounded-lg border border-slate-300 bg-white px-4 py-2.5 outline-none transition focus:border-sigel-primary focus:ring-2 focus:ring-sigel-primary/40';

/** Circunscripción con los derivados que la vista necesita (se calculan una vez). */
interface Fila {
  c: Circunscripcion;
  titulo: string;
  total: number;
  /** Ventaja del 1.º sobre el 2.º, como fracción de votos válidos. */
  margen: number | null;
  /** Texto normalizado para la búsqueda (territorio, candidatos y listas). */
  texto: string;
}

function aFilas(lista: Circunscripcion[], dignidad: Dignidad): Fila[] {
  return lista.map((c) => {
    const total = c.candidatos.reduce((s, x) => s + x[2], 0);
    const [primero, segundo] = c.candidatos;
    return {
      c,
      titulo: dignidad === 'alcaldias' ? (c.canton ?? '') : c.provincia,
      total,
      margen: primero && segundo && total > 0 ? (primero[2] - segundo[2]) / total : null,
      texto: normalize(
        [c.provincia, c.canton ?? '', ...c.candidatos.flatMap(([n, o]) => [n, o])].join(' '),
      ),
    };
  });
}

export function ResultadosSeccionales2026Page() {
  const { data, isLoading, error } = useResultados2026();
  return (
    <div className="mx-auto max-w-6xl px-4 py-10">
      <header className="mb-6">
        <p className="text-xs font-semibold uppercase tracking-widest text-sigel-secondary">
          CNE · Elecciones del 29 de noviembre de 2026
        </p>
        <h1 className="mt-1 font-display text-3xl font-extrabold tracking-tight md:text-4xl">
          Resultados elecciones seccionales 2026
        </h1>
        <p className="mt-2 max-w-3xl text-lg text-slate-600">
          Prefecturas y alcaldías del Ecuador según el escrutinio del Consejo Nacional Electoral.
          Las autoridades electas asumen el {fechaPosesionLegible()}.
        </p>
      </header>

      <DataBoundary loading={isLoading} error={error}>
        {data ? <Resultados data={data} /> : <EnPreparacion />}
      </DataBoundary>
    </div>
  );
}

function EnPreparacion() {
  return (
    <Card className="py-14 text-center">
      <h2 className="font-display text-xl font-bold">Resultados en preparación</h2>
      <p className="mx-auto mt-2 max-w-xl text-slate-600">
        Estamos procesando y validando los datos del CNE. Esta sección se completará en cuanto
        estén listos.
      </p>
    </Card>
  );
}

function Resultados({ data }: { data: Resultados2026Json }) {
  const [dignidad, setDignidad] = useState<Dignidad>('alcaldias');
  const [q, setQ] = useState('');
  const [provincia, setProvincia] = useState('TODAS');
  const [soloAbiertas, setSoloAbiertas] = useState(false);

  const filas = useMemo(
    () => ({
      alcaldias: aFilas(data.alcaldias, 'alcaldias'),
      prefecturas: aFilas(data.prefecturas, 'prefecturas'),
    }),
    [data],
  );
  const todas = filas[dignidad];
  const provincias = useMemo(
    () => [...new Set(todas.map((f) => f.c.provincia))].sort((a, b) => a.localeCompare(b, 'es')),
    [todas],
  );
  const lista = useMemo(() => {
    const base = filterByQuery(todas, ['texto'], q).filter(
      (f) =>
        (provincia === 'TODAS' || f.c.provincia === provincia) &&
        (!soloAbiertas || f.c.definido === false),
    );
    // Si la búsqueda nombra un territorio, ese va primero (antes que los
    // candidatos que solo comparten apellido con él).
    const nq = normalize(q);
    if (!nq) return base;
    const esTerritorio = (f: Fila) =>
      normalize(`${f.c.provincia} ${f.c.canton ?? ''}`).includes(nq);
    return [...base.filter(esTerritorio), ...base.filter((f) => !esTerritorio(f))];
  }, [todas, q, provincia, soloAbiertas]);
  const grupos = useMemo(() => {
    const m = new Map<string, Fila[]>();
    for (const f of lista) {
      const g = m.get(f.c.provincia);
      if (g) g.push(f);
      else m.set(f.c.provincia, [f]);
    }
    return [...m.entries()];
  }, [lista]);

  const abiertas = [...data.prefecturas, ...data.alcaldias].filter((c) => c.definido === false);
  const provisional = data.escrutinio?.estado !== 'oficial';
  const actasPct = data.escrutinio?.actas_pct;
  const corte = data.fecha_corte ? fmtFecha.format(new Date(data.fecha_corte)) : null;

  return (
    <>
      <div
        className={`mb-6 rounded-xl border px-4 py-3 text-sm ${
          provisional
            ? 'border-amber-200 bg-amber-50 text-amber-900'
            : 'border-emerald-200 bg-emerald-50 text-emerald-900'
        }`}
      >
        <strong>{provisional ? 'Resultados provisionales' : 'Resultados oficiales'}</strong>
        {actasPct != null && ` · ${fmtPct.format(actasPct / 100)} de actas escrutadas`}
        {corte && ` · corte del ${corte}`}.
        {provisional && ' Pueden cambiar hasta la proclamación oficial del CNE.'}
      </div>

      <div className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat
          value={actasPct != null ? fmtPct.format(actasPct / 100) : '—'}
          label="Actas de alcaldía escrutadas"
        />
        <Stat value={data.prefecturas.length} label="Prefecturas" />
        <Stat value={data.alcaldias.length} label="Alcaldías" />
        <Stat value={abiertas.length} label="Carreras por definir" />
      </div>

      <Card className="mb-6">
        <div className="grid gap-3 md:grid-cols-[auto_1fr_minmax(0,14rem)]">
          <div
            role="group"
            aria-label="Dignidad"
            className="grid grid-cols-2 gap-1 rounded-lg bg-slate-100 p-1"
          >
            {(
              [
                ['alcaldias', `Alcaldías (${data.alcaldias.length})`],
                ['prefecturas', `Prefecturas (${data.prefecturas.length})`],
              ] as const
            ).map(([d, label]) => (
              <button
                key={d}
                type="button"
                aria-pressed={dignidad === d}
                onClick={() => setDignidad(d)}
                className={`whitespace-nowrap rounded-md px-3 py-2 text-sm font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sigel-primary ${
                  dignidad === d
                    ? 'bg-surface text-sigel-primary shadow-sm'
                    : 'text-slate-500 hover:text-slate-700'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
          <input
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Buscar cantón, provincia, candidato o lista…"
            aria-label="Buscar en los resultados"
            className={CONTROL_CLS}
          />
          <select
            value={provincia}
            onChange={(e) => setProvincia(e.target.value)}
            aria-label="Filtrar por provincia"
            className={CONTROL_CLS}
          >
            <option value="TODAS">Todas las provincias</option>
            {provincias.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>
        </div>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3 text-sm">
          <label className="inline-flex min-h-11 cursor-pointer items-center gap-2 text-slate-700">
            <input
              type="checkbox"
              checked={soloAbiertas}
              onChange={(e) => setSoloAbiertas(e.target.checked)}
              className="h-4 w-4 accent-sigel-primary"
            />
            Solo carreras por definir ({abiertas.length})
          </label>
          <p className="text-xs text-muted" aria-live="polite">
            Mostrando <strong>{lista.length}</strong> de {todas.length}{' '}
            {dignidad === 'alcaldias' ? 'alcaldías' : 'prefecturas'}.
          </p>
        </div>
      </Card>

      {lista.length === 0 ? (
        <Card className="py-14 text-center text-slate-500">
          No se encontraron resultados. Ajusta la búsqueda o los filtros.
        </Card>
      ) : (
        <div className="overflow-hidden rounded-xl border border-line bg-surface shadow-sm">
          {grupos.map(([prov, items]) => (
            <section key={prov} aria-label={dignidad === 'alcaldias' ? prov : undefined}>
              {dignidad === 'alcaldias' && (
                <h2 className="border-b border-line bg-slate-50 px-4 py-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
                  {prov} <span className="font-normal">· {items.length}</span>
                </h2>
              )}
              <ul className="divide-y divide-slate-100">
                {items.map((f) => (
                  <FilaResultado key={f.c.id ?? `${f.c.provincia}-${f.titulo}`} f={f} />
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}

      <NotasMetodologicas />
    </>
  );
}

/** Una circunscripción: resumen siempre visible y detalle de candidatos desplegable. */
function FilaResultado({ f }: { f: Fila }) {
  const { c, total } = f;
  const lider = c.candidatos[0];
  const abierta = c.definido === false;
  return (
    <li>
      <details className="group">
        <summary className="flex min-h-14 cursor-pointer list-none items-center gap-3 px-4 py-3 transition hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-sigel-primary [&::-webkit-details-marker]:hidden">
          <div className="min-w-0 flex-1">
            <div className="truncate font-semibold">{f.titulo}</div>
            <div className="truncate text-sm text-slate-600">
              {abierta && <span className="font-medium text-amber-800">Lidera: </span>}
              {lider ? lider[0] : '—'}
              {lider && <span className="text-slate-400"> · {lider[1]}</span>}
            </div>
          </div>
          {abierta && (
            <span className="hidden shrink-0 rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-800 sm:inline">
              Por definir
            </span>
          )}
          <div className="w-20 shrink-0 text-right tabular-nums sm:w-32">
            <div className="font-display font-bold">
              {lider && total > 0 ? fmtPct.format(lider[2] / total) : '—'}
            </div>
            {f.margen != null && (
              <div className="text-xs text-slate-500" title="Ventaja sobre el segundo lugar">
                <span className="sr-only sm:not-sr-only">ventaja </span>+
                {fmtPts.format(f.margen * 100)} pts
              </div>
            )}
          </div>
          <svg
            viewBox="0 0 24 24"
            aria-hidden="true"
            className="h-4 w-4 shrink-0 text-slate-400 transition-transform duration-200 group-open:rotate-180"
          >
            <path d="M6 9l6 6 6-6" fill="none" stroke="currentColor" strokeWidth="2" />
          </svg>
        </summary>

        <div className="border-t border-slate-100 bg-slate-50/60 px-4 py-4">
          <ol className="space-y-3">
            {c.candidatos.map(([nombre, org, votos], i) => (
              <li key={`${nombre}-${org}`} className="text-sm">
                <div className="mb-1 flex items-baseline justify-between gap-3">
                  <span className="min-w-0">
                    <span className={i === 0 ? 'font-semibold' : 'font-medium'}>{nombre}</span>{' '}
                    <span className="whitespace-nowrap text-slate-500">· {org}</span>
                  </span>
                  <span className="shrink-0 tabular-nums text-slate-600">
                    {fmtNum.format(votos)} ·{' '}
                    <strong>{total > 0 ? fmtPct.format(votos / total) : '—'}</strong>
                  </span>
                </div>
                <div aria-hidden="true">
                  <ProgressBar
                    value={total > 0 ? (votos / total) * 100 : 0}
                    color={i === 0 ? 'var(--color-sigel-primary)' : '#94a3b8'}
                  />
                </div>
              </li>
            ))}
          </ol>
          <div className="mt-4 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
            <span>
              {fmtNum.format(total)} votos válidos
              {c.actas &&
                ` · ${fmtNum.format(c.actas[0])}${
                  c.actas[1] != null ? ` de ${fmtNum.format(c.actas[1])}` : ''
                } actas`}
              {abierta && ' · el primer lugar aún puede cambiar'}
            </span>
            {c.id ? (
              <Link
                to={`/gad/${c.id}`}
                className="inline-flex min-h-11 items-center font-semibold text-sigel-primary hover:underline"
              >
                Ver ficha del GAD →
              </Link>
            ) : (
              c.nota && <span>Sin ficha en SIGEL: {c.nota}.</span>
            )}
          </div>
        </div>
      </details>
    </li>
  );
}

function NotasMetodologicas() {
  return (
    <Card className="mt-8">
      <h2 className="font-display text-lg font-bold">Sobre estos datos</h2>
      <ul className="mt-3 list-disc space-y-1.5 pl-5 text-sm text-slate-600">
        <li>
          Fuente: portal de actas del CNE (
          <a
            href="https://actas2027.cne.gob.ec/"
            target="_blank"
            rel="noopener noreferrer"
            className="font-medium text-sigel-primary hover:underline"
          >
            actas2027.cne.gob.ec
          </a>
          ). Los porcentajes se calculan sobre votos válidos, sin blancos ni nulos.
        </li>
        <li>
          Una carrera figura <strong>por definir</strong> cuando las actas que faltan podrían
          cambiar al primer lugar; ahí solo se indica quién lidera.
        </li>
        <li>
          Los archivos de resultados del CNE no incluyen nombres de candidatos ni de
          organizaciones: los nombres se leyeron del texto impreso de las actas (pueden faltar
          tildes) y la organización se identifica por su número de lista (las alianzas, con
          guiones).
        </li>
        <li>Las actas de prefectura no imprimen el nombre de la viceprefectura.</li>
        <li>
          Sevilla Don Bosco (Morona Santiago) es un cantón nuevo: se muestra su resultado, pero
          aún no tiene ficha en SIGEL.
        </li>
        <li>
          Juntas parroquiales rurales: pendientes. El CNE publica sus votos por organización y la
          presidencia de cada junta se define tras la posesión.
        </li>
      </ul>
    </Card>
  );
}
