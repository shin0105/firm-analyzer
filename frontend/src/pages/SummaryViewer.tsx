import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Link, useLocation, useSearchParams } from 'react-router-dom';
import { ArrowLeft, ArrowUpRight, FileText, Search, X } from 'lucide-react';
import { getFirmDetail, getHiring, getResultsSummary, getTaxonomy, searchFirms } from '../lib/data';
import { useAsync, type AsyncState } from '../lib/useAsync';
import { useMediaQuery } from '../lib/useMediaQuery';
import {
  parseResultsSummary,
  type FirmDetail,
  type FirmListItem,
  type FirmListResponse,
  type RosterStatus,
  type Taxonomy,
  type TaxonomyEntry,
} from '../lib/types';
import { categoryLabel, categoryTone, categoryViews } from '../lib/categories';
import {
  REVENUE_BANDS,
  STAFF_BANDS,
  alertLabel,
  bandOf,
  formatEok,
  hasAlert,
  mmaSearchUrl,
  type Band,
} from '../lib/facts';
import { groupByField, rosterLine, subFields, type SubField } from '../lib/fields';
import { cx, formatCount, shortPlace } from '../lib/format';
import { splitSummary } from '../lib/summary';
import { ErrorState, LoadingState, Spinner } from '../components/States';
import Markdown from '../components/Markdown';
import Highlight from '../components/Highlight';
import { AiLine } from '../components/AiNotice';
import PostingCard from '../components/PostingCard';
import { careersPageOf, formatStamp, hostOf, postingsOf, todayInKorea } from '../lib/hiring';

/** How long typing must pause before the search reaches the URL and the API. */
const SEARCH_DEBOUNCE_MS = 250;

/** One line that scrolls sideways on phones and wraps on wider screens. */
const CHIP_ROW =
  '-mx-4 flex min-w-0 gap-1.5 overflow-x-auto px-4 [scrollbar-width:none] md:mx-0 md:flex-wrap md:overflow-visible md:px-0';

/** Offered when a search finds nothing. */
const EXAMPLE_QUERIES = ['반도체', 'LLM', '신약', '자율주행'];

const CONFIDENCE: Record<string, { label: string; steps: number }> = {
  high: { label: '높음', steps: 3 },
  medium: { label: '보통', steps: 2 },
  low: { label: '낮음', steps: 1 },
};

/** Every filter but the area, for a view that starts over. */
const NO_FILTERS = {
  field: '',
  vertical: '',
  job_industry: '',
  staff: '',
  revenue: '',
  alert: '',
  segmented: '',
  hiring: '',
};

/** The open firm, addressed the way `GET /api/firms/:category/:name` expects. */
interface Selection {
  categoryId: string;
  name: string;
  address: string;
}

/** Taxonomy ids to their Korean names. */
interface Names {
  /** The sub-fields the list is grouped by. */
  fields: Map<string, SubField>;
  verticals: Map<string, string>;
  businessModels: Map<string, string>;
  valueChain: Map<string, string>;
  /** 사람인 업종 groups and subs share one map: the filter accepts either id. */
  jobIndustry: Map<string, string>;
}

function buildNames(taxonomy: Taxonomy | null): Names {
  const byId = (entries?: TaxonomyEntry[]) => new Map((entries ?? []).map((e) => [e.id, e.name]));
  const jobIndustry = new Map<string, string>();
  for (const group of taxonomy?.job_industry?.groups ?? []) {
    jobIndustry.set(group.id, group.name);
    for (const sub of group.subs ?? []) jobIndustry.set(sub.id, sub.name);
  }
  return {
    fields: subFields(taxonomy),
    verticals: byId(taxonomy?.verticals),
    businessModels: byId(taxonomy?.business_models),
    valueChain: byId(taxonomy?.value_chain),
    jobIndustry,
  };
}

/** Where a job seeker would find the firm on 사람인: "IT·웹·통신 › 솔루션·SI·ERP·CRM". */
function jobLine(names: Names, group: string | null | undefined, sub: string | null | undefined): string {
  if (!group || group === 'unknown') return '';
  const main = names.jobIndustry.get(group) ?? group;
  return sub ? `${main} › ${names.jobIndustry.get(sub) ?? sub}` : main;
}

function countBy(firms: FirmListItem[], keys: (firm: FirmListItem) => (string | null)[]): Map<string, number> {
  const counts = new Map<string, number>();
  for (const firm of firms) {
    for (const key of keys(firm)) {
      if (key) counts.set(key, (counts.get(key) ?? 0) + 1);
    }
  }
  return counts;
}

/** One band of a published figure. Firms without the figure are in none of them. */
function BandSelect({
  id,
  label,
  bands,
  value,
  counts,
  onChange,
}: {
  id: string;
  label: string;
  bands: Band[];
  value: string;
  counts: Map<string, number>;
  onChange: (value: string) => void;
}) {
  return (
    <>
      <label className="visually-hidden" htmlFor={id}>
        {label}
      </label>
      <select
        id={id}
        className="select-chip"
        data-active={Boolean(value)}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      >
        <option value="">{label} 전체</option>
        {bands.map((band) => {
          const count = counts.get(band.id) ?? 0;
          return (
            <option key={band.id} value={band.id} disabled={count === 0 && band.id !== value}>
              {band.label} ({count})
            </option>
          );
        })}
      </select>
    </>
  );
}

function Meter({ steps }: { steps: number }) {
  return (
    <span className="meter mr-2" aria-hidden="true">
      {[1, 2, 3].map((step) => (
        <i key={step} data-off={step > steps ? '' : undefined} />
      ))}
    </span>
  );
}

/** A firm's details on phones: rises from the bottom over the list, which keeps its place. */
function FirmSheet({
  open,
  onClose,
  labelledBy,
  children,
}: {
  open: boolean;
  onClose: () => void;
  labelledBy: string;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  return (
    <dialog
      ref={ref}
      className="sheet"
      aria-labelledby={labelledBy}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onClick={(event) => {
        // A click on the dimmed area outside the sheet lands on the dialog itself.
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="flex justify-center pt-2.5 pb-1" aria-hidden="true">
        <span className="h-[5px] w-10 rounded-full bg-line" />
      </div>
      <button type="button" className="btn-icon absolute top-2.5 right-3" onClick={onClose} aria-label="닫기">
        <X size={20} strokeWidth={1.75} aria-hidden="true" />
      </button>
      <div className="scroll-area flex-1 px-5 pt-2 pb-[calc(1.5rem+env(safe-area-inset-bottom))]">{children}</div>
    </dialog>
  );
}

/** Says that a firm has left the active list, and what it is called there now. */
function DroppedNotice({
  name,
  roster,
  activeYear,
  onOpen,
}: {
  name: string;
  roster: RosterStatus;
  activeYear: number | null;
  onOpen: (selection: Selection) => void;
}) {
  const { successor } = roster;
  return (
    <div className="rounded-xl bg-warn-tint px-4 py-3 text-sm">
      <p className="font-bold text-warn">{activeYear ?? '현재'}년 인원배정 명단에 없는 업체예요</p>
      <p className="mt-0.5 text-ink-2">
        {roster.year}년 명단까지만 있었어요. 지금 지정 업체인지는{' '}
        <a className="link" href={mmaSearchUrl(name)} target="_blank" rel="noopener noreferrer">
          병역일터
        </a>
        에서 확인하세요.
      </p>
      {successor && (
        <p className="mt-1.5 text-ink-2">
          {successor.relation === '사명 변경'
            ? `회사 이름이 바뀌어 ${activeYear}년 명단에는 이렇게 올라 있어요: `
            : `같은 회사의 연구소가 ${activeYear}년 명단에 있어요: `}
          {successor.firm && successor.category_id ? (
            <button
              type="button"
              className="link text-left"
              onClick={() =>
                onOpen({ categoryId: successor.category_id ?? '', name: successor.firm ?? '', address: '' })
              }
            >
              {successor.name}
            </button>
          ) : (
            <b>{successor.name}</b>
          )}
        </p>
      )}
    </div>
  );
}

/**
 * The firm's job postings from the last crawl, under its facts, and the way to its
 * own careers page. Nothing when it has neither.
 */
function FirmPostings({ categoryId, name }: { categoryId: string; name: string }) {
  const hiring = useAsync(() => getHiring()).data;
  const today = useMemo(() => todayInKorea(), []);
  if (!hiring) return null;
  const postings = postingsOf(hiring.postings, categoryId, name);
  const careersPage = careersPageOf(hiring.careers_pages, categoryId, name);
  if (postings.length === 0 && !careersPage) return null;
  const careersLink = careersPage && (
    <a className="link" href={careersPage.url} target="_blank" rel="noopener noreferrer">
      {hostOf(careersPage.url)}
      <ArrowUpRight className="ml-0.5 inline align-[-2px]" size={13} strokeWidth={2} aria-hidden="true" />
      <span className="visually-hidden"> (새 창)</span>
    </a>
  );
  if (postings.length === 0) {
    // The page was found but no opening could be read from it: the link is still the way in.
    return (
      <section aria-labelledby="firm-postings-heading" className="border-t border-line pt-4">
        <h3 id="firm-postings-heading" className="text-[15px] font-bold">
          채용 공고
        </h3>
        <p className="mt-1 text-[13px] leading-relaxed text-ink-2">
          읽어 온 공고는 없어요. 업체 채용 페이지에서 직접 확인하세요: {careersLink}
        </p>
      </section>
    );
  }
  const roleNames = new Map(hiring.roles.map((role) => [role.id, role.name]));
  const sourceNames = new Map(hiring.sources.map((source) => [source.id, source.name]));
  const open = postings.filter((posting) => posting.open).length;
  return (
    <section aria-labelledby="firm-postings-heading" className="border-t border-line pt-4">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <h3 id="firm-postings-heading" className="text-[15px] font-bold">
          채용 공고 <span className="font-mono text-[13px] font-medium text-meta">{open}건 모집 중</span>
        </h3>
        <span className="caption">
          {formatStamp(hiring.fetched_at)} 수집 ·{' '}
          <Link className="link" to="/hiring">
            전체 공고
          </Link>
        </span>
      </div>
      {careersLink && <p className="caption mt-1">업체 채용 페이지 {careersLink}</p>}
      <ul className="divide-y divide-line">
        {postings.map((posting) => (
          <li key={posting.id}>
            <PostingCard
              posting={posting}
              roleName={roleNames.get(posting.role ?? 'other') ?? '기타'}
              sourceName={sourceNames.get(posting.source) ?? posting.source}
              today={today}
              showFirm={false}
            />
          </li>
        ))}
      </ul>
    </section>
  );
}

function FirmDetailView({
  selected,
  detail,
  names,
  term,
  headingId,
  activeYear,
  onOpen,
}: {
  selected: Selection;
  detail: AsyncState<FirmDetail | null>;
  names: Names;
  term: string;
  headingId: string;
  activeYear: number | null;
  onOpen: (selection: Selection) => void;
}) {
  const data = detail.status === 'success' ? detail.data : null;
  const parts = useMemo(() => (data ? splitSummary(data.summary, data.name) : null), [data]);
  const seg = data?.segmentation ?? null;
  const place = shortPlace(data?.address || selected.address);
  const website = parts?.facts.find((fact) => fact.href);
  const field = seg?.field?.sub ? names.fields.get(seg.field.sub) : undefined;
  const dropped = data?.roster?.status === 'dropped';
  const listed = rosterLine(data?.roster);

  const facts: { label: string; value: ReactNode }[] = [];
  if (field) {
    facts.push({
      label: '분야',
      value: (
        <>
          {categoryLabel(field.group)} › {field.name}
          {field.note && <span className="ml-2 text-xs font-normal text-meta">{field.note}</span>}
        </>
      ),
    });
  }
  if (seg) {
    const job = jobLine(names, seg.job_industry?.group, seg.job_industry?.sub);
    if (job) facts.push({ label: '사람인 업종', value: job });
    const verticals = seg.verticals.filter((id) => id !== 'none');
    if (verticals.length) {
      facts.push({ label: '기술', value: verticals.map((id) => names.verticals.get(id) ?? id).join(' · ') });
    }
    if (seg.business_model) {
      facts.push({ label: '사업 모델', value: names.businessModels.get(seg.business_model) ?? seg.business_model });
    }
    if (seg.value_chain) {
      facts.push({ label: '가치사슬', value: names.valueChain.get(seg.value_chain) ?? seg.value_chain });
    }
    const confidence = CONFIDENCE[seg.confidence?.sector ?? ''];
    if (confidence) {
      facts.push({
        label: '분류 확신도',
        value: (
          <>
            <Meter steps={confidence.steps} />
            {confidence.label}
          </>
        ),
      });
    }
  }
  const { employees, revenue, alerts = [] } = data?.facts ?? {};
  if (employees) {
    facts.push({
      label: '직원 수',
      value: (
        <>
          {formatCount(employees.count)}명
          <span className="ml-2 text-xs font-normal text-meta">{employees.as_of} 기준</span>
        </>
      ),
    });
  }
  if (revenue) {
    facts.push({
      label: '매출',
      value: (
        <>
          {formatEok(revenue.eok)}
          <span className="ml-2 text-xs font-normal text-meta">{revenue.year}년</span>
        </>
      ),
    });
  }
  if (listed) facts.push({ label: `${data?.roster?.year ?? ''} 명단`.trim(), value: listed });
  for (const fact of parts?.facts ?? []) {
    facts.push({
      label: fact.label,
      value: (
        <>
          {fact.href ? (
            <a className="link font-medium" href={fact.href} target="_blank" rel="noopener noreferrer">
              {fact.value}
            </a>
          ) : (
            fact.value
          )}
          {fact.note && <span className="ml-2 text-xs text-meta">{fact.note}</span>}
        </>
      ),
    });
  }
  // When and how the summary was researched; older summaries never recorded it.
  if (data?.researched_at) {
    facts.push({
      label: '조사',
      value: (
        <>
          {data.researched_at}
          {data.research_method && <span className="ml-2 text-xs text-meta">{data.research_method}</span>}
          {data.relabelled_at && <span className="ml-2 text-xs text-meta">재분류 {data.relabelled_at}</span>}
        </>
      ),
    });
  }

  const mapLink = `/firms?q=${encodeURIComponent(selected.name)}`;

  return (
    <article className="grid gap-5">
      <header className="grid gap-2.5">
        <div className="flex flex-wrap gap-1.5">
          <span className="pill">
            <span className="swatch" style={{ background: categoryTone(selected.categoryId) }} aria-hidden="true" />
            {field?.name ?? categoryLabel(selected.categoryId, data?.category)}
          </span>
          {place && <span className="pill">{place}</span>}
          {dropped && <span className="pill pill-dropped">{activeYear} 명단 제외</span>}
          {data && !seg && !dropped && <span className="pill">짧은 요약만 있음</span>}
        </div>
        <h2 id={headingId} className="text-[22px] leading-snug font-extrabold tracking-[-0.025em] md:text-2xl">
          {dropped ? <s className="name-dropped">{selected.name}</s> : selected.name}
        </h2>
        <AiLine />
      </header>
      {dropped && data?.roster && <DroppedNotice name={selected.name} roster={data.roster} activeYear={activeYear} onOpen={onOpen} />}
      {alerts.map((alert) => (
        <div key={`${alert.kind}-${alert.date}`} className="rounded-xl bg-warn-tint px-4 py-3 text-sm">
          <p className="font-bold text-warn">
            {alertLabel(alert.kind)} <span className="font-medium">({alert.date})</span>
          </p>
          <p className="mt-0.5 text-ink-2">
            {alert.text}{' '}
            <a className="link" href={alert.url} target="_blank" rel="noopener noreferrer">
              출처
            </a>
          </p>
        </div>
      ))}

      {detail.status === 'loading' && (
        <div className="grid gap-3" role="status">
          <span className="visually-hidden">요약을 불러오는 중입니다</span>
          {['100%', '92%', '96%', '60%'].map((width) => (
            <div key={width} className="skeleton h-4" style={{ width }} aria-hidden="true" />
          ))}
        </div>
      )}
      {detail.status === 'error' && <ErrorState message={detail.error ?? ''} onRetry={detail.reload} />}

      {data && (
        <>
          {facts.length > 0 && (
            <dl className="border-t border-line">
              {facts.map((fact) => (
                <div
                  key={fact.label}
                  className="grid grid-cols-[5.5rem_minmax(0,1fr)] gap-4 border-b border-line py-2.5 text-sm md:grid-cols-[6.5rem_minmax(0,1fr)]"
                >
                  <dt className="text-meta">{fact.label}</dt>
                  <dd className="font-medium [overflow-wrap:anywhere]">{fact.value}</dd>
                </div>
              ))}
            </dl>
          )}

          <div className="flex flex-wrap gap-2">
            {website?.href && (
              <a className="btn btn-primary" href={website.href} target="_blank" rel="noopener noreferrer">
                홈페이지 열기
                <ArrowUpRight size={16} strokeWidth={2} aria-hidden="true" />
              </a>
            )}
            <Link className={cx('btn', website?.href ? 'btn-secondary' : 'btn-primary')} to={mapLink}>
              지도에서 보기
            </Link>
            <a
              className="btn btn-secondary"
              href={mmaSearchUrl(selected.name)}
              target="_blank"
              rel="noopener noreferrer"
              title="병무청 병역일터의 전문연구요원 지정 업체 검색을 열어요"
            >
              병역일터에서 확인
              <ArrowUpRight size={16} strokeWidth={2} aria-hidden="true" />
            </a>
          </div>

          <FirmPostings categoryId={selected.categoryId} name={selected.name} />

          {data.summary.trim() && parts ? (
            <div className="border-t border-line pt-5">
              <Markdown content={parts.body} highlight={term} />
            </div>
          ) : (
            <p className="rounded-xl bg-canvas px-4 py-3 text-sm text-meta">
              이 업체는 아직 요약이 없어요. summary.md 파일이 만들어지면 여기에 나와요.
            </p>
          )}
        </>
      )}
    </article>
  );
}

export default function SummaryViewer() {
  const location = useLocation();
  // Category, search and filters all live in the URL so a view is linkable
  // and the 개요 page can jump straight to a category or a search.
  const [searchParams, setSearchParams] = useSearchParams();
  const categoryParam = searchParams.get('category') ?? '';
  const qParam = searchParams.get('q') ?? '';
  const fieldParam = searchParams.get('field') ?? '';
  const verticalParam = searchParams.get('vertical') ?? '';
  const jobParam = searchParams.get('job_industry') ?? '';
  const staffParam = searchParams.get('staff') ?? '';
  const revenueParam = searchParams.get('revenue') ?? '';
  const alertOnly = searchParams.get('alert') === 'true';
  const hiringOnly = searchParams.get('hiring') === 'true';
  const segmentedOnly = searchParams.get('segmented') === 'true';
  // The list shows the active 인원배정 list; this switches to the firms that left it.
  const showDropped = searchParams.get('roster') === 'dropped';

  const updateParams = useCallback(
    (patch: Record<string, string>) => {
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          for (const [key, value] of Object.entries(patch)) {
            if (value) next.set(key, value);
            else next.delete(key);
          }
          return next;
        },
        { replace: true },
      );
    },
    [setSearchParams],
  );

  // The input answers every keystroke; the URL, and so the request, follows
  // once typing pauses. A URL change from elsewhere (back/forward, a link from
  // 개요) rewrites the input.
  const [draft, setDraft] = useState(qParam);
  const [syncedQ, setSyncedQ] = useState(qParam);
  if (qParam !== syncedQ) {
    setSyncedQ(qParam);
    setDraft(qParam);
  }
  useEffect(() => {
    const next = draft.trim() ? draft : '';
    if (next === qParam) return;
    const timer = window.setTimeout(() => updateParams({ q: next }), SEARCH_DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [draft, qParam, updateParams]);

  // Arriving from the search button or the "/" key puts the cursor here.
  const searchRef = useRef<HTMLInputElement>(null);
  const focusSearch = Boolean((location.state as { focusSearch?: boolean } | null)?.focusSearch);
  useEffect(() => {
    if (focusSearch) searchRef.current?.focus();
  }, [focusSearch, location.key]);

  const summary = useAsync(async () => parseResultsSummary(await getResultsSummary()));
  const categories = useMemo(() => categoryViews(summary.data?.categories ?? []), [summary.data]);
  const roster = summary.data?.overview?.roster ?? null;
  const activeYear = roster?.year ?? null;

  const taxonomy = useAsync(getTaxonomy);
  // "none" is never stored on a firm, so filtering by it could only come up empty.
  const verticals = useMemo(
    () => (taxonomy.data?.verticals ?? []).filter((v) => v.id !== 'none'),
    [taxonomy.data],
  );
  const names = useMemo(() => buildNames(taxonomy.data), [taxonomy.data]);
  // "unknown" is a fallback, not something to browse by.
  const jobGroups = useMemo(
    () => (taxonomy.data?.job_industry?.groups ?? []).filter((g) => g.id !== 'unknown'),
    [taxonomy.data],
  );

  // A stale bookmark can name an id that no longer exists; once the valid ids
  // are known, such a value is treated as unset.
  // A sub-field names its own area, so a link only needs `field`.
  const field = names.fields.get(fieldParam) ?? null;
  const categoryId = field?.group ?? categoryParam;
  const category = summary.data ? (categories.some((c) => c.id === categoryId) ? categoryId : '') : categoryId;
  const vertical = taxonomy.data
    ? verticals.some((v) => v.id === verticalParam)
      ? verticalParam
      : ''
    : verticalParam;
  const jobIndustry = taxonomy.data ? (names.jobIndustry.has(jobParam) ? jobParam : '') : jobParam;
  const staff = STAFF_BANDS.some((band) => band.id === staffParam) ? staffParam : '';
  const revenue = REVENUE_BANDS.some((band) => band.id === revenueParam) ? revenueParam : '';
  const searchTerm = qParam.trim();
  const filtering = Boolean(
    searchTerm || category || vertical || jobIndustry || staff || revenue || alertOnly || hiringOnly || segmentedOnly,
  );

  // Only the search term goes to the server. Category and segmentation are
  // narrowed here, so every chip and option can say how many firms it leaves.
  const firms = useAsync(
    () => searchFirms({ q: searchTerm || undefined, roster: showDropped ? 'dropped' : undefined }),
    [searchTerm, showDropped],
  );

  // Keep the previous result on screen while a refined search loads, rather
  // than flashing a spinner on every pause in typing.
  const [shownFirms, setShownFirms] = useState<FirmListResponse | null>(null);
  if (firms.data && firms.data !== shownFirms) {
    setShownFirms(firms.data);
  }
  const base = firms.status === 'error' ? null : (firms.data ?? shownFirms);
  const refreshing = firms.status === 'loading' && base !== null;

  const all = base?.firms ?? [];
  const staffOf = (f: FirmListItem) => bandOf(STAFF_BANDS, f.employees);
  const revenueOf = (f: FirmListItem) => bandOf(REVENUE_BANDS, f.revenue_eok);
  const keep: Record<string, (f: FirmListItem) => boolean> = {
    segmented: (f) => !segmentedOnly || f.segmented,
    category: (f) => !category || f.category_id === category,
    field: (f) => !field || f.field_sub === field.id,
    vertical: (f) => !vertical || f.verticals.includes(vertical),
    // A 대분류 id matches every 중분류 under it.
    job: (f) => !jobIndustry || f.job_industry_group === jobIndustry || f.job_industry_sub === jobIndustry,
    staff: (f) => !staff || staffOf(f) === staff,
    revenue: (f) => !revenue || revenueOf(f) === revenue,
    alert: (f) => !alertOnly || hasAlert(f),
    hiring: (f) => !hiringOnly || Boolean(f.postings),
  };
  /** The firms every filter keeps, but for the named ones: what a filter's own options count. */
  const keptWithout = (...open: string[]) =>
    all.filter((f) => Object.entries(keep).every(([name, test]) => open.includes(name) || test(f)));

  const visible = keptWithout();
  const categoryCounts = countBy(keptWithout('category', 'field'), (f) => [f.category_id]);
  const fieldCounts = countBy(keptWithout('field'), (f) => [f.field_sub ?? null]);
  const verticalCounts = countBy(keptWithout('vertical'), (f) => f.verticals);
  const jobCounts = countBy(keptWithout('job'), (f) => [f.job_industry_group, f.job_industry_sub]);
  const staffCounts = countBy(keptWithout('staff'), (f) => [staffOf(f)]);
  const revenueCounts = countBy(keptWithout('revenue'), (f) => [revenueOf(f)]);
  const alertCount = keptWithout('alert').filter(hasAlert).length;
  const hiringCount = keptWithout('hiring').filter((f) => f.postings).length;
  // Before the first result arrives, the chips show the category totals.
  const chipCount = (id: string | null) =>
    base
      ? id
        ? (categoryCounts.get(id) ?? 0)
        : [...categoryCounts.values()].reduce((a, b) => a + b, 0)
      : id
        ? (categories.find((c) => c.id === id)?.count ?? 0)
        : (summary.data?.total ?? 0);
  // Label filters only help once some firms have labels.
  const showSegmentFilters =
    taxonomy.status === 'success' &&
    (all.some((f) => f.segmented) || Boolean(field || vertical || jobIndustry || segmentedOnly));
  // Older snapshots have no figures.
  const showFactFilters = Boolean(staff || revenue || alertOnly) || all.some((f) => f.employees || f.revenue_eok);
  // The sub-fields of the chosen area that hold a firm, plus the chosen one.
  const areaFields = [...names.fields.values()].filter(
    (sub) => sub.group === category && ((fieldCounts.get(sub.id) ?? 0) > 0 || sub.id === field?.id),
  );
  // Headings help browsing. A search is ordered by relevance, and one sub-field needs no heading.
  const groups =
    !searchTerm && !field && visible.some((f) => f.field_sub)
      ? groupByField(
          visible,
          categories.map((c) => c.id),
          names.fields,
        )
      : null;

  const [selected, setSelected] = useState<Selection | null>(null);
  // A link from a job posting opens its firm straight away.
  const openFirm = (location.state as { openFirm?: Selection } | null)?.openFirm;
  const [openedKey, setOpenedKey] = useState('');
  if (openFirm && openedKey !== location.key) {
    setOpenedKey(location.key);
    setSelected(openFirm);
  }
  // Full summaries are fetched one at a time, only for the firm being read.
  const detail = useAsync(async () => {
    if (!selected) return null;
    return getFirmDetail(selected.categoryId, selected.name);
  }, [selected?.categoryId, selected?.name]);

  const isDesktop = useMediaQuery('(min-width: 1024px)');

  const resetFilters = () => {
    setDraft('');
    updateParams({ ...NO_FILTERS, q: '', category: '' });
  };

  const runExample = (query: string) => {
    setDraft(query);
    updateParams({ ...NO_FILTERS, q: query, category: '', roster: '' });
  };

  const scopeText = showDropped ? `${activeYear ?? ''} 명단에서 빠진 업체` : activeYear ? `${activeYear} 명단` : '전체';
  const statusText = !base
    ? ''
    : filtering
      ? `${formatCount(visible.length)}곳 · ${scopeText} ${formatCount(base.total)}곳 중`
      : `${scopeText} ${formatCount(visible.length)}곳`;

  const detailView = selected && (
    <FirmDetailView
      selected={selected}
      detail={detail}
      names={names}
      term={searchTerm}
      headingId="firm-detail-heading"
      activeYear={activeYear}
      onOpen={setSelected}
    />
  );

  const firmItem = (firm: FirmListItem) => {
    const current = selected?.categoryId === firm.category_id && selected?.name === firm.name;
    const dropped = firm.roster?.status === 'dropped';
    const jobSub = firm.job_industry_sub ? names.jobIndustry.get(firm.job_industry_sub) : undefined;
    const sub = firm.field_sub ? names.fields.get(firm.field_sub) : undefined;
    const meta = [
      // The heading above already says it in a grouped list.
      !groups && (sub?.name ?? categoryLabel(firm.category_id, firm.category)),
      jobSub && `사람인 ${jobSub}`,
      shortPlace(firm.address),
    ]
      .filter(Boolean)
      .join(' · ');
    return (
      <li key={`${firm.category_id}/${firm.name}`}>
        <button
          type="button"
          aria-current={current}
          onClick={() => setSelected({ categoryId: firm.category_id, name: firm.name, address: firm.address })}
          className={cx(
            'grid w-full gap-0.5 rounded-xl px-3 py-2.5 text-left transition-colors',
            current ? 'bg-pen-tint' : 'hover:bg-canvas',
          )}
        >
          <span className="flex min-w-0 items-center gap-2">
            <span className={cx('truncate text-[14.5px] leading-snug font-bold', current && 'text-pen')}>
              {dropped ? (
                <s className="name-dropped">
                  <Highlight text={firm.name} term={searchTerm} />
                </s>
              ) : (
                <Highlight text={firm.name} term={searchTerm} />
              )}
            </span>
            {dropped && <span className="pill pill-dropped flex-none">{activeYear} 제외</span>}
            {Boolean(firm.postings) && (
              <span className="pill flex-none bg-pen-tint font-bold text-pen">채용 {firm.postings}</span>
            )}
            {firm.alerts?.map((kind) => (
              <span key={kind} className="pill pill-dropped flex-none">
                {alertLabel(kind)}
              </span>
            ))}
          </span>
          <span className="flex min-w-0 items-center gap-1.5 text-xs text-meta">
            <span className="swatch size-2" style={{ background: categoryTone(firm.category_id) }} aria-hidden="true" />
            <span className="truncate">{meta}</span>
          </span>
          {firm.roster?.successor && (
            <span className="truncate text-xs font-medium text-ink-2">
              {activeYear} 명단 이름: {firm.roster.successor.name}
            </span>
          )}
          {firm.snippet && (
            <span className="line-clamp-2 text-[13px] leading-normal text-ink-2">
              <Highlight text={firm.snippet} term={searchTerm} />
            </span>
          )}
        </button>
      </li>
    );
  };

  return (
    <div className="flex flex-col gap-4 lg:h-full">
      <header className="page-header mb-0">
        <h1 className="page-title">업체 요약</h1>
        <p className="page-subtitle">
          {activeYear
            ? `${activeYear}년 전문연구요원 인원배정 명단에 있는 업체를 분야별로 찾고 AI 요약을 읽어요`
            : '업체 이름이나 키워드로 찾고, AI가 정리한 요약을 읽어요'}
        </p>
      </header>

      {summary.status === 'error' && (
        <p className="text-sm text-meta">분야 목록을 불러오지 못했어요. {summary.error}</p>
      )}
      {categories.length > 0 && (
        <section aria-label="분야 고르기" className="card grid grid-cols-1 gap-3 px-4 py-3.5 md:px-5 md:py-4">
          {showDropped && (
            <div className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-xl bg-warn-tint px-3.5 py-2.5 text-sm">
              <p className="text-ink-2">
                <b className="text-warn">{activeYear} 명단에서 빠진 업체</b>를 보고 있어요. 예전 명단에는 있었지만{' '}
                {activeYear}년 인원배정 명단에는 없어요.
              </p>
              <button
                type="button"
                className="btn btn-secondary btn-sm ml-auto"
                onClick={() => updateParams({ roster: '', category: '', field: '' })}
              >
                <ArrowLeft size={15} strokeWidth={2} aria-hidden="true" />
                {activeYear} 명단으로
              </button>
            </div>
          )}
          <div className="flex items-center gap-3">
            <div role="group" aria-label="분야" className={CHIP_ROW}>
              <button
                type="button"
                className="chip"
                aria-pressed={!category}
                onClick={() => updateParams({ category: '', field: '' })}
              >
                전체
                <span className="chip-count">{formatCount(chipCount(null))}</span>
              </button>
              {categories.map((cat) => {
                const count = chipCount(cat.id);
                return (
                  <button
                    key={cat.id}
                    type="button"
                    className="chip"
                    aria-pressed={category === cat.id}
                    data-empty={count === 0}
                    onClick={() => updateParams({ category: cat.id, field: '' })}
                  >
                    <span className="swatch" style={{ background: cat.tone }} aria-hidden="true" />
                    {cat.label}
                    <span className="chip-count">{formatCount(count)}</span>
                  </button>
                );
              })}
            </div>
            {!showDropped && Boolean(roster?.dropped) && (
              <button
                type="button"
                className="ml-auto hidden flex-none text-[13px] font-medium text-meta hover:text-ink md:block"
                onClick={() => updateParams({ ...NO_FILTERS, roster: 'dropped', category: '' })}
              >
                <s>빠진 업체</s> {formatCount(roster?.dropped ?? 0)}곳 보기
              </button>
            )}
          </div>

          {areaFields.length > 0 && (
            <div role="group" aria-label={`${categoryLabel(category)} 세부 분야`} className={cx(CHIP_ROW, 'border-t border-line pt-3')}>
              <button
                type="button"
                className="chip chip-sub"
                aria-pressed={!field}
                onClick={() => updateParams({ category, field: '' })}
              >
                세부 전체
              </button>
              {areaFields.map((sub) => (
                <button
                  key={sub.id}
                  type="button"
                  className="chip chip-sub"
                  aria-pressed={field?.id === sub.id}
                  title={sub.note}
                  onClick={() => updateParams({ category, field: sub.id })}
                >
                  {sub.name}
                  <span className="chip-count">{formatCount(fieldCounts.get(sub.id) ?? 0)}</span>
                </button>
              ))}
            </div>
          )}
          {field?.note && <p className="text-[13px] text-meta">{field.name}: {field.note}</p>}
        </section>
      )}

      <div className="grid grid-cols-1 gap-4 lg:min-h-0 lg:flex-1 lg:grid-cols-[minmax(340px,400px)_minmax(0,1fr)] lg:grid-rows-[minmax(0,1fr)]">
        <section aria-label="업체 목록" className="card flex flex-col p-0 md:p-0 lg:min-h-0">
          {/* On phones the search stays pinned under the top bar while the list scrolls. */}
          <div className="sticky top-14 z-10 rounded-t-card bg-card px-4 pt-4 pb-3 lg:static">
            <div className="flex h-11 items-center gap-2 rounded-xl bg-canvas pr-1.5 pl-3 focus-within:outline-2 focus-within:outline-pen">
              <Search size={17} strokeWidth={1.75} className="flex-none text-meta" aria-hidden="true" />
              <label className="visually-hidden" htmlFor="firm-search">
                업체 이름이나 요약 내용으로 찾기
              </label>
              <input
                ref={searchRef}
                id="firm-search"
                type="search"
                enterKeyHint="search"
                autoComplete="off"
                placeholder="업체 이름이나 키워드"
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                className="h-full min-w-0 flex-1 bg-transparent text-[15px] font-semibold placeholder:font-normal placeholder:text-meta focus-visible:outline-none [&::-webkit-search-cancel-button]:hidden"
              />
              {draft ? (
                <button
                  type="button"
                  className="grid size-8 flex-none place-items-center rounded-full"
                  onClick={() => {
                    setDraft('');
                    updateParams({ q: '' });
                    searchRef.current?.focus();
                  }}
                  aria-label="검색어 지우기"
                >
                  <span className="grid size-[18px] place-items-center rounded-full bg-faint text-card">
                    <X size={11} strokeWidth={3} aria-hidden="true" />
                  </span>
                </button>
              ) : (
                <kbd className="kbd mr-1 hidden lg:inline-block" aria-hidden="true">
                  /
                </kbd>
              )}
            </div>
          </div>

          <div className="grid gap-3 border-b border-line px-4 pb-3">
            {showSegmentFilters && (
              <div role="group" aria-label="세분류 필터" className="grid gap-1.5">
                <div className="grid grid-cols-2 gap-1.5 [&>select]:w-full">
                  {jobGroups.length > 0 && (
                    <>
                      <label className="visually-hidden" htmlFor="filter-job-industry">
                        사람인 업종
                      </label>
                      <select
                        id="filter-job-industry"
                        className="select-chip"
                        data-active={Boolean(jobIndustry)}
                        value={jobIndustry}
                        onChange={(event) => updateParams({ job_industry: event.target.value })}
                      >
                        <option value="">사람인 업종 전체</option>
                        {jobGroups.map((group) => {
                          const groupCount = jobCounts.get(group.id) ?? 0;
                          return (
                            <optgroup key={group.id} label={group.name}>
                              <option value={group.id} disabled={groupCount === 0 && group.id !== jobIndustry}>
                                {group.name} 전체 ({groupCount})
                              </option>
                              {(group.subs ?? []).map((sub) => {
                                const count = jobCounts.get(sub.id) ?? 0;
                                return (
                                  <option key={sub.id} value={sub.id} disabled={count === 0 && sub.id !== jobIndustry}>
                                    {sub.name} ({count})
                                  </option>
                                );
                              })}
                            </optgroup>
                          );
                        })}
                      </select>
                    </>
                  )}

                  <label className="visually-hidden" htmlFor="filter-vertical">
                    기술
                  </label>
                  <select
                    id="filter-vertical"
                    className="select-chip"
                    data-active={Boolean(vertical)}
                    value={vertical}
                    onChange={(event) => updateParams({ vertical: event.target.value })}
                  >
                    <option value="">기술 전체</option>
                    {verticals.map((v) => {
                      const count = verticalCounts.get(v.id) ?? 0;
                      return (
                        <option key={v.id} value={v.id} disabled={count === 0 && v.id !== vertical}>
                          {v.name} ({count})
                        </option>
                      );
                    })}
                  </select>

                  {showFactFilters && (
                    <>
                      <BandSelect
                        id="filter-staff"
                        label="직원 수"
                        bands={STAFF_BANDS}
                        value={staff}
                        counts={staffCounts}
                        onChange={(value) => updateParams({ staff: value })}
                      />
                      <BandSelect
                        id="filter-revenue"
                        label="매출"
                        bands={REVENUE_BANDS}
                        value={revenue}
                        counts={revenueCounts}
                        onChange={(value) => updateParams({ revenue: value })}
                      />
                    </>
                  )}
                </div>
                <div className="flex flex-wrap gap-1.5">
                  <button
                    type="button"
                    className="chip"
                    aria-pressed={segmentedOnly}
                    onClick={() => updateParams({ segmented: segmentedOnly ? '' : 'true' })}
                  >
                    자세히 조사한 업체만
                  </button>
                  {(hiringCount > 0 || hiringOnly) && (
                    <button
                      type="button"
                      className="chip"
                      aria-pressed={hiringOnly}
                      onClick={() => updateParams({ hiring: hiringOnly ? '' : 'true' })}
                    >
                      채용 중
                      <span className="chip-count">{formatCount(hiringCount)}</span>
                    </button>
                  )}
                  {(alertCount > 0 || alertOnly) && (
                    <button
                      type="button"
                      className="chip"
                      aria-pressed={alertOnly}
                      onClick={() => updateParams({ alert: alertOnly ? '' : 'true' })}
                    >
                      파산·회생·거래정지
                      <span className="chip-count">{formatCount(alertCount)}</span>
                    </button>
                  )}
                </div>
              </div>
            )}
            {taxonomy.status === 'error' && (
              <p className="text-[13px] text-meta">
                분류 목록을 불러오지 못해 세부 분야·사람인 업종·기술 필터를 쓸 수 없어요.
              </p>
            )}

            <div className="flex min-h-5 items-center gap-2" aria-live="polite">
              <span className="caption">{statusText}</span>
              {refreshing && <Spinner small label="찾는 중" />}
              {filtering && (
                <button
                  type="button"
                  className="ml-auto text-[13px] font-semibold text-ink-2 hover:text-ink"
                  onClick={resetFilters}
                >
                  필터 모두 지우기
                </button>
              )}
            </div>
          </div>

          <div className="scroll-area px-2 py-2 lg:flex-1">
            {firms.status === 'loading' && !base && <LoadingState message="업체 목록을 불러오는 중..." />}
            {firms.status === 'error' && <ErrorState message={firms.error ?? ''} onRetry={firms.reload} />}

            {base && visible.length === 0 && (
              <div className="grid justify-items-center gap-3 px-4 py-10 text-center">
                <p className="font-bold">
                  {searchTerm ? `'${searchTerm}' 검색 결과가 없어요` : '조건에 맞는 업체가 없어요'}
                </p>
                {Boolean(base.dropped_matches) && (
                  <button type="button" className="link text-[13.5px]" onClick={() => updateParams({ ...NO_FILTERS, roster: 'dropped', category: '' })}>
                    {activeYear} 명단에서 빠진 업체 중에는 {formatCount(base.dropped_matches ?? 0)}곳 있어요
                  </button>
                )}
                <p className="text-sm text-meta">이렇게 찾아보세요</p>
                <div className="flex flex-wrap justify-center gap-1.5">
                  {EXAMPLE_QUERIES.filter((q) => q !== searchTerm).map((query) => (
                    <button key={query} type="button" className="chip" onClick={() => runExample(query)}>
                      {query}
                    </button>
                  ))}
                </div>
                {filtering && (
                  <button type="button" className="link text-[13.5px]" onClick={resetFilters}>
                    필터 모두 지우기
                  </button>
                )}
              </div>
            )}

            {visible.length > 0 && groups && (
              <div aria-busy={refreshing} className="grid gap-4">
                {groups.map((group) => (
                  <section key={group.key} aria-label={group.sub?.name ?? `${categoryLabel(group.categoryId)} 세부 분류 전`}>
                    <h2 className="sticky top-0 z-[1] flex items-baseline gap-2 bg-card px-3 pt-2 pb-1.5 text-[13px] font-bold">
                      <span
                        className="swatch translate-y-px"
                        style={{ background: categoryTone(group.categoryId) }}
                        aria-hidden="true"
                      />
                      {!category && (
                        <span className="font-medium text-meta">{categoryLabel(group.categoryId)} ›</span>
                      )}
                      {group.sub?.name ?? '세부 분류 전'}
                      <span className="chip-count">{formatCount(group.firms.length)}</span>
                      {!group.sub && <span className="text-xs font-normal text-meta">짧은 요약만 있는 업체</span>}
                    </h2>
                    <ul className="grid gap-0.5">{group.firms.map(firmItem)}</ul>
                  </section>
                ))}
              </div>
            )}
            {visible.length > 0 && !groups && (
              <ul aria-label="검색 결과" aria-busy={refreshing} className="grid gap-0.5">
                {visible.map(firmItem)}
              </ul>
            )}
            {!showDropped && visible.length > 0 && searchTerm && Boolean(base?.dropped_matches) && (
              <p className="px-3 py-3 text-[13px] text-meta">
                {activeYear} 명단에서 빠진 업체 중에도 {formatCount(base?.dropped_matches ?? 0)}곳 있어요.{' '}
                <button type="button" className="link" onClick={() => updateParams({ ...NO_FILTERS, roster: 'dropped', category: '' })}>
                  보기
                </button>
              </p>
            )}
            {!showDropped && !searchTerm && Boolean(roster?.dropped) && base && (
              <p className="px-3 py-3 text-[13px] text-meta md:hidden">
                <button type="button" className="link" onClick={() => updateParams({ ...NO_FILTERS, roster: 'dropped', category: '' })}>
                  {activeYear} 명단에서 빠진 업체 {formatCount(roster?.dropped ?? 0)}곳 보기
                </button>
              </p>
            )}
          </div>
        </section>

        {isDesktop && (
          <section aria-label="업체 요약" className="card scroll-area px-8 py-7 lg:min-h-0">
            {detailView ?? (
              <div className="grid h-full place-content-center justify-items-center gap-2 p-8 text-center">
                <FileText size={28} strokeWidth={1.5} className="mb-1 text-faint" aria-hidden="true" />
                <p className="font-bold">업체를 고르면 요약이 여기에 나와요</p>
                <p className="max-w-xs text-sm text-meta">
                  검색어는 목록과 요약 안에서 형광펜으로 표시돼요.
                </p>
              </div>
            )}
          </section>
        )}
      </div>

      {!isDesktop && (
        <FirmSheet open={selected !== null} onClose={() => setSelected(null)} labelledBy="firm-detail-heading">
          {detailView}
        </FirmSheet>
      )}
    </div>
  );
}
