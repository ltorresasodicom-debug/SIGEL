import { Link, useParams } from 'react-router-dom';
import { useSigelData } from '@/hooks/useSigelData';
import { DIMENSIONES } from '@/evaluation-engine';
import type { Nivel } from '@/evaluation-engine/types';
import { Badge, Card, DataBoundary, ProgressBar, SemaforoDot } from '@/components/ui';
import { Button } from '@/components/Button';
import { colorPorIngel } from '@/lib/colores';
import { useRankingsPorGad } from '@/features/ranking';
import { useParroquias } from '@/hooks/useParroquias';
import { ELECCION_SECCIONAL, fechaPosesionLegible, yaAsumieron } from '@/config/electoral';
import type {
  AutoridadElecta,
  Eleccion2026,
  FinanzasDpe,
  Gad,
  IndicadorDataset,
} from '@/types/sigel';

const fmtUsd = new Intl.NumberFormat('es-EC', {
  style: 'currency',
  currency: 'USD',
  maximumFractionDigits: 0,
});

const fmtFechaEc = new Intl.DateTimeFormat('es-EC', {
  day: 'numeric',
  month: 'long',
  year: 'numeric',
  timeZone: 'America/Guayaquil',
});

const MESES_ES = [
  '', 'enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio',
  'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre',
];

function PanelFinanzasDpe({ d }: { d: FinanzasDpe | null }) {
  if (!d) {
    return (
      <div className="rounded-xl border border-slate-200 bg-slate-50/60 p-5">
        <div className="font-display font-semibold">Ejecución presupuestaria</div>
        <p className="mt-2 text-sm text-slate-500">Sin reporte DPE para este cantón.</p>
      </div>
    );
  }
  const ejec = d.ejecucionPct;
  const ejecCapado = Math.max(0, Math.min(100, ejec));
  return (
    <div className="rounded-xl border border-slate-200 p-5">
      <div className="flex items-center justify-between gap-3">
        <div>
          <div className="font-display font-semibold">Ejecución presupuestaria</div>
          <div className="text-xs text-slate-500">
            DPE LOTAIP Núm. 6 · corte a {MESES_ES[d.mesCorte] ?? '—'} 2024
          </div>
        </div>
        <div
          className="font-display text-3xl font-extrabold tabular-nums"
          style={{ color: colorPorIngel(ejecCapado) }}
        >
          {ejec.toFixed(1)}%
        </div>
      </div>
      <div className="mt-4 space-y-3 text-sm">
        <div className="flex justify-between">
          <span className="text-slate-600">Presupuesto anual</span>
          <span className="font-display font-bold tabular-nums">{fmtUsd.format(d.presupuesto)}</span>
        </div>
        <div className="flex justify-between">
          <span className="text-slate-600">Gasto anual</span>
          <span className="font-display font-bold tabular-nums">{fmtUsd.format(d.gasto)}</span>
        </div>
        <ProgressBar value={ejecCapado} color={colorPorIngel(ejecCapado)} />
      </div>
    </div>
  );
}

function PanelInec({ titulo, sigla, d }: { titulo: string; sigla: string; d: IndicadorDataset | null }) {
  if (!d) {
    return (
      <div className="rounded-xl border border-slate-200 bg-slate-50/60 p-5">
        <div className="font-display font-semibold">{titulo}</div>
        <p className="mt-2 text-sm text-slate-500">Sin reporte INEC para este cantón.</p>
      </div>
    );
  }
  return (
    <div className="rounded-xl border border-slate-200 p-5">
      <div className="flex items-center justify-between gap-3">
        <div>
          <div className="font-display font-semibold">{titulo}</div>
          <div className="text-xs text-slate-500">{sigla}</div>
        </div>
        <div
          className="font-display text-3xl font-extrabold tabular-nums"
          style={{ color: colorPorIngel(d.indice ?? 0) }}
        >
          {d.indice != null ? d.indice.toFixed(1) : '—'}
        </div>
      </div>
      <div className="mt-4 space-y-3">
        {(
          [
            ['Capacidad institucional', d.institucional],
            ['Operación del servicio', d.operacion],
          ] as const
        ).map(([label, v]) =>
          v == null ? null : (
            <div key={label}>
              <div className="mb-1 flex justify-between text-sm">
                <span className="text-slate-600">{label}</span>
                <span className="font-display font-bold tabular-nums">{v.toFixed(1)}</span>
              </div>
              <ProgressBar value={v} color={colorPorIngel(v)} />
            </div>
          ),
        )}
      </div>
    </div>
  );
}

export function GadPage() {
  const { id } = useParams<{ id: string }>();
  const { data, isLoading, error } = useSigelData();
  const gad = data?.gads.find((g) => g.id === id);

  return (
    <div className="mx-auto max-w-5xl px-4 py-10">
      <DataBoundary loading={isLoading} error={error}>
        {!gad ? (
          <div className="py-16 text-center">
            <h1 className="font-display text-2xl font-bold">GAD no encontrado</h1>
            <Link to="/ranking" className="mt-3 inline-block font-semibold text-sigel-primary">
              ← Volver al ranking
            </Link>
          </div>
        ) : (
          <>
            <Link to="/ranking" className="text-sm font-semibold text-sigel-primary hover:underline">
              ← Volver al ranking
            </Link>

            <Card className="mt-4 grid items-center gap-6 md:grid-cols-3">
              <div className="md:col-span-2">
                <span className="text-xs uppercase tracking-widest text-slate-500">{gad.tipo}</span>
                <h1 className="mt-1 font-display text-3xl font-extrabold tracking-tight">
                  {gad.nombre}
                </h1>
                <p className="mt-1 text-slate-600">{gad.provincia}</p>
                <div className="mt-4 grid grid-cols-2 gap-4 text-sm">
                  <div>
                    <div className="text-xs uppercase tracking-wider text-slate-500">
                      {gad.electo ? 'Autoridad en funciones' : 'Autoridad'}
                    </div>
                    <div className="font-semibold">{gad.autoridad}</div>
                    <div className="text-xs text-slate-500">
                      {gad.cargo} ·{' '}
                      {gad.autoridadAnterior
                        ? ELECCION_SECCIONAL.periodoElecto
                        : ELECCION_SECCIONAL.periodoActual}
                    </div>
                    {gad.autoridadAnterior && (
                      <div className="mt-1 text-xs text-slate-400">
                        Administración anterior: {gad.autoridadAnterior.autoridad}
                      </div>
                    )}
                  </div>
                  <div>
                    <div className="text-xs uppercase tracking-wider text-slate-500">
                      Partido / Coalición
                    </div>
                    <div className="font-semibold">{gad.partido || '—'}</div>
                    {gad.porcentajeVotos != null && (
                      <div className="text-xs text-slate-500">
                        {(gad.porcentajeVotos * 100).toFixed(1)}% en elecciones{' '}
                        {gad.autoridadAnterior
                          ? ELECCION_SECCIONAL.anioNueva
                          : ELECCION_SECCIONAL.anioAnterior}
                      </div>
                    )}
                  </div>
                </div>
                {gad.electo && (
                  <AutoridadElectaAviso e={gad.electo} eleccion={data?.eleccion2026} />
                )}
              </div>
              <div className="rounded-xl bg-slate-50 p-6 text-center">
                <div className="text-xs uppercase tracking-widest text-slate-500">INGEL</div>
                <div className="mt-1 font-display text-6xl font-extrabold tabular-nums text-sigel-primary">
                  {gad.ingel.toFixed(1)}
                </div>
                <div className="mt-2 flex items-center justify-center gap-2">
                  <Badge nivel={gad.nivel} />
                  <SemaforoDot semaforo={gad.semaforo} />
                </div>
              </div>
            </Card>

            <Card className="mt-5">
              <h2 className="mb-4 font-display text-xl font-bold">Perfil por dimensión</h2>
              <div className="space-y-4">
                {DIMENSIONES.map((d) => {
                  const v = gad.dims[d.codigo];
                  return (
                    <div key={d.codigo}>
                      <div className="mb-1 flex justify-between text-sm">
                        <span className="flex items-center gap-2">
                          <span
                            className="inline-block h-2.5 w-2.5 rounded-full"
                            style={{ background: d.color }}
                          />
                          <span className="font-medium">{d.nombre}</span>
                          <span className="text-xs text-slate-400">
                            ({(d.peso * 100).toFixed(0)}%)
                          </span>
                        </span>
                        <span className="font-display font-bold tabular-nums">{v.toFixed(1)}</span>
                      </div>
                      <ProgressBar value={v} color={d.color} />
                    </div>
                  );
                })}
              </div>
            </Card>

            <Card className="mt-5">
              <h2 className="mb-3 font-display text-xl font-bold">Índices complementarios</h2>
              <div className="grid grid-cols-2 gap-4 text-center md:grid-cols-4">
                {(
                  [
                    ['INGEL', gad.ingel],
                    ['IRI · riesgo', gad.iri],
                    ['Transp. digital', (gad.dims.transparencia + gad.dims.innovacion) / 2],
                    [
                      'Calidad democrática',
                      (gad.dims.legitimidad + gad.dims.participacion + gad.dims.transparencia) / 3,
                    ],
                  ] as const
                ).map(([label, v]) => (
                  <div key={label} className="rounded-lg bg-slate-50 p-4">
                    <div className="text-xs uppercase tracking-wider text-slate-500">{label}</div>
                    <div className="font-display text-2xl font-bold tabular-nums">
                      {v.toFixed(1)}
                    </div>
                  </div>
                ))}
              </div>
            </Card>

            {(gad.indicadores || gad.finanzasDpe) && (
              <Card className="mt-5">
                <h2 className="font-display text-xl font-bold">Indicadores oficiales 2024</h2>
                <p className="mb-5 mt-1 text-sm text-slate-500">
                  Servicios municipales según el Censo INEC GADM 2024 y ejecución
                  presupuestaria publicada vía DPE (LOTAIP Núm. 6). Complementan
                  el INGEL; no lo modifican.
                </p>
                <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
                  <PanelInec
                    titulo="Residuos sólidos"
                    sigla="GIRS · gestión integral"
                    d={gad.indicadores?.girs ?? null}
                  />
                  <PanelInec
                    titulo="Agua potable y alcantarillado"
                    sigla="APA · cobertura y operación"
                    d={gad.indicadores?.apa ?? null}
                  />
                  <PanelFinanzasDpe d={gad.finanzasDpe ?? null} />
                </div>
              </Card>
            )}

            {gad.tipo === 'MUNICIPAL' && data?.eleccion2026?.parroquias && (
              <JuntasParroquiales gad={gad} />
            )}

            <HistoricoRanking gadId={gad.id} />

            <div className="mt-6 text-center">
              <Button to="/evaluar" variant="accent" size="lg">
                📋 Crear mi evaluación ciudadana
              </Button>
            </div>
          </>
        )}
      </DataBoundary>
    </div>
  );
}

/**
 * Autoridad electa el 29-nov-2026 que aún no asume (periodo de transición).
 * Si la carrera sigue abierta (`definido === false`) solo se dice quién lidera.
 */
function AutoridadElectaAviso({ e, eleccion }: { e: AutoridadElecta; eleccion?: Eleccion2026 }) {
  const abierta = e.definido === false;
  const provisional = eleccion != null && eleccion.estado !== 'oficial';
  return (
    <div
      className={`mt-4 rounded-lg border px-4 py-3 text-sm ${
        abierta ? 'border-amber-200 bg-amber-50' : 'border-sigel-primary/20 bg-sigel-primary/5'
      }`}
    >
      <div
        className={`text-xs uppercase tracking-wider ${
          abierta ? 'text-amber-800' : 'text-sigel-primary'
        }`}
      >
        {abierta
          ? 'Por definir · escrutinio en curso'
          : `Autoridad electa · ${ELECCION_SECCIONAL.periodoElecto}`}
      </div>
      <div className="mt-0.5 font-semibold">{abierta ? `Lidera: ${e.autoridad}` : e.autoridad}</div>
      {e.vice && <div className="text-xs text-slate-600">Viceprefectura: {e.vice}</div>}
      <div className="text-xs text-slate-500">
        {e.partido || '—'}
        {e.votosPct != null && ` · ${(e.votosPct * 100).toFixed(1)}% de votos válidos`}
        {!abierta && ` · asume el ${fechaPosesionLegible()}`}
      </div>
      {provisional && (
        <div className="mt-1 text-xs text-slate-500">
          Resultados provisionales del CNE
          {eleccion.actasPct != null && ` · ${eleccion.actasPct.toFixed(1)}% de actas`}
          {eleccion.fechaCorte && ` · corte del ${fmtFechaEc.format(new Date(eleccion.fechaCorte))}`}
        </div>
      )}
    </div>
  );
}

/**
 * Directorio de juntas parroquiales rurales del cantón: se pide bajo demanda
 * (un archivo por provincia) y no se muestra si aún no hay datos publicados.
 */
function JuntasParroquiales({ gad }: { gad: Gad }) {
  const { data } = useParroquias(gad.provincia);
  const juntas = data?.byCanton[gad.id] ?? [];
  if (juntas.length === 0) return null;
  const asumieron = yaAsumieron();
  return (
    <Card className="mt-5">
      <h2 className="font-display text-xl font-bold">Juntas parroquiales rurales</h2>
      <p className="mb-4 mt-1 text-sm text-slate-500">
        {asumieron
          ? `Presidentes en funciones · periodo ${ELECCION_SECCIONAL.periodoElecto}.`
          : `Presidentes electos el 29 de noviembre de 2026 · asumen el ${fechaPosesionLegible()}.`}{' '}
        Fuente: CNE.
      </p>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="text-xs uppercase tracking-wider text-slate-500">
            <tr>
              <th scope="col" className="py-2 pr-4 font-medium">Parroquia</th>
              <th scope="col" className="py-2 pr-4 font-medium">Presidente/a</th>
              <th scope="col" className="py-2 font-medium">Organización</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {juntas.map((j) => (
              <tr key={j.parroquia}>
                <td className="py-2 pr-4">{j.parroquia}</td>
                <td className="py-2 pr-4 font-semibold">{j.presidente}</td>
                <td className="py-2 text-slate-600">{j.partido || '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

/**
 * Histórico de ranking del GAD a lo largo de los períodos almacenados en
 * `public.rankings`. Se oculta si Supabase no está configurado o si no hay
 * datos longitudinales para este GAD aún.
 */
function HistoricoRanking({ gadId }: { gadId: string }) {
  const { data, isLoading } = useRankingsPorGad(gadId);
  if (isLoading) return null;
  if (!data || data.length === 0) return null;
  return (
    <Card className="mt-5">
      <h2 className="mb-3 font-display text-xl font-bold">📈 Histórico de ranking</h2>
      <p className="mb-4 text-sm text-slate-500">
        Evolución del puntaje INGEL en los períodos evaluados (lectura del backend).
      </p>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="bg-slate-100 text-left text-xs uppercase tracking-wider text-slate-600">
              <th className="px-3 py-2 font-semibold">Período</th>
              <th className="px-3 py-2 text-right font-semibold">INGEL</th>
              <th className="px-3 py-2 text-center font-semibold">Nivel</th>
              <th className="px-3 py-2 text-right font-semibold">Posición</th>
            </tr>
          </thead>
          <tbody>
            {data.map((r) => (
              <tr key={r.id} className="border-t border-line">
                <td className="px-3 py-2 font-medium">{r.periodo}</td>
                <td className="px-3 py-2 text-right font-display font-bold tabular-nums text-sigel-primary">
                  {Number(r.score_total).toFixed(1)}
                </td>
                <td className="px-3 py-2 text-center">
                  <Badge nivel={r.nivel as Nivel} />
                </td>
                <td className="px-3 py-2 text-right tabular-nums">
                  {r.posicion != null ? `#${r.posicion}` : '—'}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}
