// SIGEL — Tipos del modelo de datos enriquecido (runtime).
import type { DimensionCodigo, Nivel, Semaforo } from '@/evaluation-engine/types';

export type TipoGad = 'PROVINCIAL' | 'MUNICIPAL';

/** Coordenada [lat, lng] (formato Leaflet). */
export type Coord = [number, number];

export type DimScoreMap = Record<DimensionCodigo, number>;

/** Sub-índices INEC de un dataset. */
export interface IndicadorDataset {
  indice: number | null;
  institucional: number | null;
  operacion: number | null;
}

/** Indicadores oficiales INEC 2024 de un cantón. */
export interface IndicadorInec {
  canton: string;
  girs: IndicadorDataset | null;
  apa: IndicadorDataset | null;
}

/**
 * Ejecución presupuestaria 2024 publicada vía LOTAIP Núm. 6 (DPE), por GAD.
 * Los montos son la suma de cuentas hoja del clasificador presupuestario; el
 * cómputo y la fuente cruda se documentan en `scripts/build_seed_dpe_finanzas.py`.
 */
export interface FinanzasDpe {
  /** Presupuesto anual asignado en USD. */
  presupuesto: number;
  /** Gasto anual devengado en USD. */
  gasto: number;
  /** Ejecución presupuestaria: devengado / presupuesto * 100. */
  ejecucionPct: number;
  /** Mes (1–12) del corte usado para este cantón. */
  mesCorte: number;
}

/** Autoridad ejecutiva electa en las seccionales del 29-nov-2026. */
export interface AutoridadElecta {
  autoridad: string;
  partido: string;
  cargo: string;
  /** Viceprefecto/a (binomio), solo en prefecturas. */
  vice?: string | null;
  /** Fracción de votos válidos (0–1) en su circunscripción. */
  votosPct?: number | null;
  /** false = escrutinio abierto: quien figura solo lidera y aún puede perder. */
  definido?: boolean;
}

/** Estado del escrutinio de las seccionales 2026 (cabecera del JSON de electas). */
export interface Eleccion2026 {
  /** 'provisional' | 'oficial' según el CNE. */
  estado: string;
  /** % de actas escrutadas en el corte (0–100). */
  actasPct: number | null;
  /** Fecha ISO del corte usado. */
  fechaCorte: string;
  /** Hay directorio parroquial publicado. */
  parroquias: boolean;
}

/** Presidente/a electo/a de una junta parroquial rural. */
export interface AutoridadParroquial {
  parroquia: string;
  presidente: string;
  partido: string;
}

/** Gobierno local enriquecido (unidad central del modelo). */
export interface Gad {
  id: string;
  tipo: TipoGad;
  nombre: string;
  provincia: string;
  canton?: string;
  autoridad: string;
  cargo: string;
  partido: string;
  alianza: boolean;
  porcentajeVotos?: number | null;
  coord: Coord;
  dims: DimScoreMap;
  ingel: number;
  nivel: Nivel;
  semaforo: Semaforo;
  iri: number;
  featureId?: string;
  indicadores?: IndicadorInec;
  finanzasDpe?: FinanzasDpe;
  /** Electa 2026 aún sin posesionarse (periodo de transición). */
  electo?: AutoridadElecta;
  /** Autoridad saliente, presente solo cuando la electa ya asumió. */
  autoridadAnterior?: { autoridad: string; partido: string };
}

export interface Asambleista {
  nombre: string;
  provincia: string;
  bancada: string;
  contacto: string;
  redes: string;
}

export interface SigelStats {
  total: number;
  municipales: number;
  provinciales: number;
  asambleistas: number;
  promedio: number;
  max: number;
  min: number;
  std: number;
  verdes: number;
  amarillos: number;
  rojos: number;
}

/** Geometría GeoJSON mínima usada por el mapa. */
export interface GeoFeature {
  type: 'Feature';
  properties: { canton_codigo: string; canton: string; provincia_codigo: string; provincia: string };
  geometry: { type: string; coordinates: unknown };
}
export interface GeoCollection {
  type: 'FeatureCollection';
  features: GeoFeature[];
}

/** Conjunto de datos completo de SIGEL. */
export interface SigelData {
  gads: Gad[];
  provincias: Gad[];
  cantones: Gad[];
  asambleistas: Asambleista[];
  stats: SigelStats;
  geojson: GeoCollection | null;
  /** Presente cuando hay autoridades electas 2026 publicadas. */
  eleccion2026?: Eleccion2026;
}
