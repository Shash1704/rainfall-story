// Shapes returned by the FastAPI backend (backend/rainfall/api/app.py).

export type Category = {
  code: "LE" | "E" | "N" | "D" | "LD" | "NR" | "ND";
  name: string;
  min: number | null;
  max: number | null;
  family: "excess" | "normal" | "deficient" | "none";
};

export type SourceRef = {
  source_id: string;
  dataset: string;
  version: string;
  doi_or_url: string;
  accessed: string;
  provisional: boolean;
};

export type Claim = {
  id: string;
  kind: string;
  region_id: string;
  statement: string;
  statement_template: string;
  values: Record<string, unknown>;
  formatted: Record<string, string>;
  unit: string;
  method: {
    name: string;
    params: Record<string, unknown>;
    alpha: number | null;
    p_value: number | null;
    ci: number[] | null;
    references: string[];
  };
  sources: SourceRef[];
  agreement: {
    score: number | null;
    label: string;
    sources_compared: string[];
    sign_agreement: string;
    components: Record<string, unknown>;
    version: string;
  } | null;
  extent: {
    region_id: string;
    region_name: string;
    bbox: number[];
    time: string[];
    season: string | null;
    point: number[] | null;
  };
  reproduce: { query_hash: string; script_path: string };
  computed_at: string;
  code_version: string;
  provisional: boolean;
  caveats: string[];
  notability: number;
  chart: Record<string, unknown>;
  category: Category | null;
};

export type Region = {
  id: string;
  name: string;
  code: string;
  kind: "country" | "state";
  n_cells: number;
  centroid: [number, number];
  bbox: [number, number, number, number];
  sources: string[];
  season_status: null | {
    claim_id: string;
    pct_of_normal: number;
    departure: number;
    total: number;
    normal: number;
    formatted: Record<string, string>;
    provisional: boolean;
    category: Category;
  };
  consensus: null | {
    claim_id: string;
    score: number;
    label: string;
    category: string;
    n_sources: number;
  };
};

export type Provenance = {
  sources: { source_id: string; dataset: string; version: string; doi_or_url: string; licence: string }[];
  method?: string;
  extent?: Record<string, unknown>;
};

export type CategoryBin = Category & { n: number; regions: string[]; claim_ids: string[] };

export type Dashboard = {
  region: Region;
  metric: {
    claim: Claim | null;
    rank: Claim | null;
    sparkline: {
      months: string[];
      total_mm: (number | null)[];
      normal_mm: number[];
      provisional: boolean[];
      provenance: Provenance;
    };
  };
  trend: {
    claim: Claim | null;
    consensus: Claim | null;
    series: { year: number[]; jjas_total_mm: number[] } | null;
  };
  consensus: Claim | null;
  spi: Claim | null;
  extremes: Claim | null;
  extreme_event: Claim | null;
  categories: {
    kind: string;
    n_regions: number;
    year: number;
    season: string;
    bins: CategoryBin[];
    source: { name: string; url: string; note: string; verified_on: string };
    provisional: boolean;
  };
  story_id: string | null;
};

export type Daily = {
  region_id: string;
  dates: string[];
  pr_mm: (number | null)[];
  normal_mm: number[];
  provisional: boolean;
  provenance: Provenance;
};

export type Story = {
  id: string;
  region_id: string;
  title: string;
  subtitle: string;
  title_claim_ids: string[];
  camera: { lon: number; lat: number };
  chapters: {
    id: string;
    kind: string;
    heading: string;
    big_number: { claim_id: string; key: string; text: string; unit: string };
    text: string[];
    claim_ids: string[];
    chart: Record<string, unknown> & { claim_id: string; type?: string };
    camera: { lon: number; lat: number; zoom: number };
    provisional: boolean;
  }[];
  claims: Record<string, Claim>;
};

export type LayerMeta = {
  layer: string;
  nlat: number;
  nlon: number;
  lat0: number;
  lon0: number;
  dlat: number;
  dlon: number;
  units: string;
  var: string;
  provisional?: boolean;
  method?: string;
  stats: { n: number; min: number | null; max: number | null; p02: number | null; p98: number | null };
  provenance: Provenance;
  [k: string]: unknown;
};
