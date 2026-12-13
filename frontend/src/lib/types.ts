/** Shapes returned by the Flask API (see `src/firm_analyzer/web/app.py`). */

export interface CategorySummary {
  id: string;
  name: string;
  count: number;
  color: string;
}

/** The firms on the active list, broken down by the labels the viewer browses by. */
export interface ResultsOverview {
  /** Firms with labels; the rest only have a short summary. */
  segmented: number;
  /** Sub-field id → firms (`fields` in `taxonomy.yml`). */
  fields: Record<string, number>;
  /** 사람인 업종 with the firms in each, most first. */
  job_industry: { group: string; sub: string | null; count: number }[];
  /** The active 인원배정 list; `dropped` firms have a summary but left the list. */
  roster: { name: string; year: number | null; rows: number; dropped: number } | null;
  /** When each kind of data was last refreshed; absent in snapshots written before it existed. */
  updated?: DataUpdated;
}

/** `overview.updated`: a null is something that has not happened yet. */
export interface DataUpdated {
  /** The day of the newest researched profile, "2026-12-09". */
  profiles: string | null;
  /** The last crawl that reached a job board, an ISO time in KST. */
  hiring: string | null;
  /** When the static snapshot was written; null from the live API. */
  snapshot: string | null;
}

/** `GET /api/results/summary` — category id → summary, plus a `total` number and the `overview`. */
export type ResultsSummaryResponse = Record<
  string,
  { name: string; count: number; color?: string } | ResultsOverview | number
>;

/** Where a firm stands on the active 인원배정 list (see `roster_index` in `core/roster.py`). */
export interface RosterStatus {
  /** `dropped`: only on an earlier list. `unlisted`: on none. */
  status: 'listed' | 'dropped' | 'unlisted';
  /** The year of the last list that names the firm. */
  year: number | null;
  /** 업종구분, e.g. "중소기업"; null unless listed. */
  kind: string | null;
  /** 배정인원 as printed: a number, or "총괄배정". */
  seats: string | null;
  /** The name a dropped firm has on the active list now, and its profile if there is one. */
  successor: {
    name: string;
    relation: string | null;
    category_id?: string | null;
    firm?: string | null;
  } | null;
}

/** A firm's place in the viewer's own tree (`fields` in `taxonomy.yml`). */
export interface FieldLabel {
  group: string;
  sub: string | null;
}

/** A firm's place on 사람인's 업종 tree (`job_industry` in `taxonomy.yml`). */
export interface JobIndustry {
  group: string;
  sub: string | null;
}

/** `segmentation.json` for a firm — see `taxonomy.yml` for the ids. */
export interface Segmentation {
  /** Absent on firms labelled before taxonomy version 8. */
  field?: FieldLabel;
  /** Absent on firms segmented before the 사람인 업종 axis existed. */
  job_industry?: JobIndustry;
  sector: string;
  subsector: string | null;
  verticals: string[];
  business_model: string;
  value_chain: string;
  profile: Record<string, string>;
  confidence: Record<string, string>;
  evidence: Record<string, string>;
  signals: string[];
  /** The registered 업종 from the 사람인 company card, kept as evidence only. */
  registered_industry?: string;
  researched_at?: string;
  method_version?: string;
}

/** When and how a summary was researched; null for summaries that predate these header lines. */
export interface ResearchProvenance {
  /** e.g. "2026-11-14 23:55 KST" */
  researched_at: string | null;
  /** e.g. "deep-research-v2 (Claude Code, in-session), taxonomy v3" */
  research_method: string | null;
  /** e.g. "2026-11-15 19:40 KST (taxonomy v3)"; null unless a later review changed the labels */
  relabelled_at: string | null;
}

export interface Firm {
  name: string;
  summary: string;
  /** Null until the firm is segmented (summarize or `firm-segment`). */
  segmentation?: Segmentation | null;
  path?: string;
}

/** `GET /api/results/:categoryId` */
export interface FirmsResponse {
  firms: Firm[];
  count: number;
}

/** One row of `GET /api/firms`: enough to list and filter, no full summary. */
/** Court and exchange events a reader should know of; see core/facts.py. */
export type AlertKind = 'bankruptcy' | 'rehabilitation' | 'trading_halt';

/** Checked figures. A null is a figure nobody publishes. */
export interface FirmFacts {
  employees: { count: number; as_of: string } | null;
  /** `eok` is 억원. */
  revenue: { eok: number; year: number } | null;
  alerts: { kind: AlertKind; date: string; text: string; url: string }[];
}

export interface FirmListItem extends ResearchProvenance {
  name: string;
  category_id: string;
  category: string;
  address: string;
  /** Null without a list to compare with; absent in older snapshots. */
  roster?: RosterStatus | null;
  segmented: boolean;
  field_group?: string | null;
  field_sub?: string | null;
  sector: string | null;
  subsector: string | null;
  verticals: string[];
  business_model: string | null;
  sector_confidence: string | null;
  job_industry_group: string | null;
  job_industry_sub: string | null;
  /** Null without a published figure; absent in older snapshots. */
  employees?: number | null;
  revenue_eok?: number | null;
  revenue_year?: number | null;
  alerts?: AlertKind[];
  /** Open job postings found by the last crawl; absent in older snapshots. */
  postings?: number;
  /** ~90 characters of summary prose, centred on the search term if any. */
  snippet: string;
}

/** One crawled job posting (see `hiring/model.py`). */
export interface JobPosting {
  /** "<source>:<the source's own number>". */
  id: string;
  /** A source id of `HiringResponse.sources`: a job board, or `careers` for a firm's own page. */
  source: string;
  /** The posting on its board or on the firm's careers page. */
  url: string;
  title: string;
  /** The firm as the board writes it. */
  company: string;
  /** Open to 전문연구요원: listed so by a board, or said so by the posting on a firm's page. */
  senmun: boolean;
  posted: string | null;
  /** Null for 상시채용 and postings without a closing date. */
  closes: string | null;
  /** new | experienced | both | any */
  career: string | null;
  /** any | high_school | associate | bachelor | master | doctor: the lowest degree accepted. */
  education: string | null;
  employment: string | null;
  salary: string | null;
  location: string | null;
  headcount: string | null;
  /** The board's own 직무 line. */
  field: string | null;
  /** A role id of `HiringResponse.roles`. */
  role: string | null;
  skills: string[];
  /** 업무 유형 read from the 담당업무 lines; absent in data from before it existed. */
  tasks?: string[];
  /** The posting's own sentences. Present only where they may be shown (the local app). */
  duties?: string[];
  requirements?: string[];
  preferred?: string[];
  /** The posting's own page was read, so skills are complete. */
  detailed: boolean;
  /** The firm pages this posting belongs to; `category_id` is null when the firm has no page. */
  firms: { name: string; category_id: string | null }[];
  first_seen: string | null;
  last_seen: string | null;
  /** False once the board no longer lists it. */
  open: boolean;
}

/** What a set of open postings asks for and does (`store.statistics`). */
export interface HiringProfile {
  postings: number;
  senmun: number;
  firms: number;
  /** Postings whose page was read: the base of `skills`. */
  detailed: number;
  skills: { name: string; group: string; count: number }[];
  /** Postings whose 담당업무 was found: the base of `tasks`. */
  with_duties?: number;
  tasks?: { name: string; count: number }[];
  education: Record<string, number>;
  career: Record<string, number>;
}

export interface HiringRole extends HiringProfile {
  id: string;
  name: string;
}

export interface HiringSource {
  id: string;
  name: string;
  operator: string;
  /** Null for the firms' own careers pages, which have no single address. */
  home: string | null;
  /** Null until the board was read once. */
  fetched_at: string | null;
  ok: boolean | null;
  listed: number | null;
  kept: number | null;
}

/** The careers page found on a firm's homepage (`hiring/careers.py`). */
export interface CareersPage {
  /** The firm pages it belongs to. */
  firms: { name: string; category_id: string }[];
  url: string;
  /** greetinghr | ninehire | recruiter | page: how its openings are read. */
  platform: string;
  /** Openings read from it by the last crawl; 0 when it has none or they could not be read. */
  postings: number;
}

/** `GET /api/hiring` and `data/hiring.json`. */
export interface HiringResponse {
  /** The last crawl that reached a board; null before the first crawl. */
  fetched_at: string | null;
  sources: HiringSource[];
  roles: { id: string; name: string }[];
  stats: {
    open: number;
    closed: number;
    senmun: number;
    listed_firms: number;
    overall: HiringProfile;
    roles: HiringRole[];
  };
  postings: JobPosting[];
  /** Absent in data from before the firms' own pages were read. */
  careers_pages?: CareersPage[];
}

/** Query parameters accepted by `GET /api/firms`; empty means "any". */
export interface FirmQuery {
  q?: string;
  category?: string;
  /** An area id or a sub-field id of `fields` in `taxonomy.yml`. */
  field?: string;
  sector?: string;
  vertical?: string;
  business_model?: string;
  /** A 사람인 대분류 (group) id or 중분류 (sub) id. */
  job_industry?: string;
  confidence?: string;
  segmented?: 'true' | 'false';
  /** Which firms to search: those on the active list (default), those that left it, or both. */
  roster?: 'current' | 'dropped' | 'all';
}

/** `GET /api/firms` */
export interface FirmListResponse {
  firms: FirmListItem[];
  count: number;
  /** Firms scanned before `q` and the filters (all of them, or one category's). */
  total: number;
  /** Firms that left the active list and match too, but were not asked for. */
  dropped_matches?: number;
}

/** `GET /api/firms/:categoryId/:firmName` */
export interface FirmDetail extends ResearchProvenance {
  name: string;
  category_id: string;
  category: string;
  address: string;
  roster?: RosterStatus | null;
  summary: string;
  segmentation: Segmentation | null;
  /** Null without facts.json; absent in older snapshots. */
  facts?: FirmFacts | null;
}

/** An id/label pair from `taxonomy.yml`. */
export interface TaxonomyEntry {
  id: string;
  name: string;
  name_en?: string;
  color?: string;
}

export interface TaxonomySector extends TaxonomyEntry {
  subsectors?: TaxonomyEntry[];
}

export interface JobIndustryGroup extends TaxonomyEntry {
  subs?: TaxonomyEntry[];
}

/** One area of the viewer; its id is a result category. */
export interface FieldGroup extends TaxonomyEntry {
  subs?: (TaxonomyEntry & { note?: string })[];
}

/** `GET /api/taxonomy` — the parts of `taxonomy.yml` the UI reads. */
export interface Taxonomy {
  sectors: TaxonomySector[];
  verticals: TaxonomyEntry[];
  business_models: TaxonomyEntry[];
  value_chain: TaxonomyEntry[];
  profile: Record<string, TaxonomyEntry[]>;
  confidence_levels?: string[];
  /** Absent before taxonomy version 8. */
  fields?: FieldGroup[];
  /** 사람인's 업종 tree, with where and when it was copied from. */
  job_industry?: {
    source?: string;
    captured_at?: string;
    groups: JobIndustryGroup[];
  };
}

/** One LLM back end as returned by `GET /api/llm/providers`. */
export interface LLMProvider {
  id: string;
  label: string;
  /** True when the server has an API key for this provider. */
  configured: boolean;
  /** True when this is the provider `config.yml` currently selects. */
  active: boolean;
  model: string;
  parser_model: string;
  /** Env var that supplies the key, for the "missing key" hint. */
  key_env: string;
  supports_native_pdf: boolean;
  notes: string;
}

/** `GET /api/llm/providers` */
export interface ProvidersResponse {
  providers: LLMProvider[];
  active: string;
}

/** `GET /api/config` */
export interface AppConfig {
  app?: {
    llm_provider?: string;
    llm_models?: Record<string, string>;
    [key: string]: unknown;
  };
  segmentation?: {
    enabled?: boolean;
    [key: string]: unknown;
  };
  summary?: {
    language?: string;
    output_format?: string;
    custom_prompt?: string;
    [key: string]: unknown;
  };
  [key: string]: unknown;
}

/** One 인원배정 list in `data/`, from `GET /api/rosters` (see `core/roster.py`). */
export interface RosterInfo {
  name: string;
  year: number | null;
  rows: number;
  columns: string[];
  /** Epoch seconds. */
  modified: number;
  /** True for the list the filter step reads. */
  active: boolean;
}

/** `GET /api/rosters` */
export interface RostersResponse {
  rosters: RosterInfo[];
  active: string | null;
}

/** A firm row of a list, as shown in a comparison. */
export type RosterRow = Partial<Record<'업종구분' | '업체명' | '소재지' | '배정인원' | '관할청', string>>;

/** `GET /api/rosters/compare` — firms new in `target`, gone from `base`. */
export interface RosterDiff {
  base: string;
  target: string;
  counts: { added: number; removed: number; kept: number };
  added: RosterRow[];
  removed: RosterRow[];
}

/** `POST /api/rosters/import` */
export interface RosterImportResult {
  success: boolean;
  roster: RosterInfo;
  /** The list that was active before the import, compared against in `diff`. */
  previous: string | null;
  activated: boolean;
  diff: RosterDiff | null;
  /** Signs the extraction lost rows, e.g. 연번 not matching the row count. */
  warnings: string[];
}

/** What a background job runs: one script, or filter then summarize. */
export type JobKind = 'filter' | 'summarize' | 'segment' | 'pipeline';

export type JobStatus = 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled';

/** A pipeline run, as returned by `/api/jobs` (see `web/jobs.py`). Times are epoch seconds. */
export interface Job {
  id: string;
  kind: JobKind;
  options: Record<string, unknown>;
  status: JobStatus;
  /** Script names in run order; `step_index` points at the current one. */
  steps: string[];
  step_index: number;
  created_at: number;
  started_at: number | null;
  finished_at: number | null;
  /** Seconds run so far (or in total), computed by the server. */
  elapsed: number | null;
  returncode: number | null;
  error: string | null;
  /** From the `[i/n]` the scripts print per firm; null until the first one. */
  progress: { current: number; total: number } | null;
  /** The script's closing `Summary: …` line, once printed. */
  summary: string | null;
  log_lines: number;
}

/** `GET /api/jobs/:id?since=n` — the job plus log lines from index `log_start`. */
export interface JobWithLog extends Job {
  log: string[];
  log_start: number;
  /** Pass as `since` on the next poll. */
  log_next: number;
  /** Lines before `log_start` were dropped from the server's bounded buffer. */
  log_truncated: boolean;
}

/** `GET /api/jobs` */
export interface JobsResponse {
  jobs: Job[];
  active: string | null;
}

/** Split a summary response into ordered categories, a total and the overview. */
export function parseResultsSummary(data: ResultsSummaryResponse): {
  categories: CategorySummary[];
  total: number;
  /** Null in snapshots written before it existed. */
  overview: ResultsOverview | null;
} {
  const categories: CategorySummary[] = [];
  let total = 0;
  let overview: ResultsOverview | null = null;

  for (const [id, value] of Object.entries(data ?? {})) {
    if (id === 'total') {
      total = typeof value === 'number' ? value : 0;
      continue;
    }
    if (id === 'overview') {
      overview = value as ResultsOverview;
      continue;
    }
    if (value && typeof value === 'object' && 'count' in value) {
      categories.push({
        id,
        name: value.name ?? id,
        count: value.count ?? 0,
        color: value.color ?? '#607D8B',
      });
    }
  }

  return { categories, total, overview };
}
