import { Fragment, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { BriefcaseBusiness, RotateCw, Search } from 'lucide-react';
import { STATIC_SITE } from '../lib/api';
import { getHiring } from '../lib/data';
import { useAsync } from '../lib/useAsync';
import {
  CAREER_LABELS,
  CAREER_ORDER,
  EDUCATION_LABELS,
  EDUCATION_ORDER,
  SOFT_SKILL_GROUP,
  formatStamp,
  todayInKorea,
} from '../lib/hiring';
import type { HiringProfile, HiringResponse, JobPosting } from '../lib/types';
import { cx, formatCount, formatShare } from '../lib/format';
import { EmptyState, ErrorState, LoadingState } from '../components/States';
import PostingCard from '../components/PostingCard';

/** Postings shown before "더 보기". */
const PAGE = 30;
/** Technical skills shown as bars; the rest are a click away in the postings. */
const SKILL_ROWS = 8;

interface Bar {
  id: string;
  label: string;
  count: number;
}

/**
 * Ranked counts as bars, each with its value. With `onSelect` the rows are
 * buttons, and the chosen one is drawn in pen like every other selection here.
 */
function BarList({
  bars,
  unit,
  selected,
  onSelect,
  labelWidth = '8.5rem',
}: {
  bars: Bar[];
  unit: string;
  selected?: string;
  onSelect?: (id: string) => void;
  labelWidth?: string;
}) {
  const max = Math.max(1, ...bars.map((bar) => bar.count));
  const columns = { gridTemplateColumns: `${labelWidth} minmax(0,1fr) 2.5rem` };
  return (
    <ul className="grid gap-0.5">
      {bars.map((bar) => {
        const active = selected === bar.id;
        const row = (
          <>
            <span className={cx('truncate', active && 'font-bold text-pen')}>{bar.label}</span>
            <span className="relative h-3">
              <span
                className={cx(
                  'absolute inset-y-0 left-0 rounded-r-[3px]',
                  active ? 'bg-pen' : 'bg-ink-2',
                  onSelect && !active && 'group-hover:bg-pen',
                )}
                style={{ width: `${(bar.count / max) * 100}%` }}
              />
            </span>
            <span className="text-right font-mono text-xs tabular-nums">
              {formatCount(bar.count)}
              <span className="visually-hidden">{unit}</span>
            </span>
          </>
        );
        return (
          <li key={bar.id}>
            {onSelect ? (
              <button
                type="button"
                aria-pressed={active}
                onClick={() => onSelect(bar.id)}
                style={columns}
                className={cx(
                  'group -mx-1.5 grid w-[calc(100%+0.75rem)] items-center gap-2.5 rounded-lg px-1.5 py-1.5 text-left text-[13px]',
                  active ? 'bg-pen-tint' : 'hover:bg-canvas',
                )}
              >
                {row}
              </button>
            ) : (
              <div style={columns} className="grid items-center gap-2.5 py-1 text-[13px]">
                {row}
              </div>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function Tile({ label, value, unit, note }: { label: string; value: string; unit?: string; note?: string }) {
  return (
    <div>
      <dt className="text-[13px] font-medium text-ink-2">{label}</dt>
      <dd className="mt-0.5 text-[28px] leading-tight font-extrabold tracking-[-0.03em] tabular-nums">
        {value}
        {unit && <span className="ml-0.5 text-base font-bold tracking-normal text-ink-2">{unit}</span>}
      </dd>
      {note && <dd className="caption mt-0.5">{note}</dd>}
    </div>
  );
}

/** "석사 이상 96 · 학사 이상 19": a split too small for a chart. */
function Split({ counts, labels, order }: { counts: Record<string, number>; labels: Record<string, string>; order: string[] }) {
  const total = Object.values(counts).reduce((sum, count) => sum + count, 0);
  const keys = Object.keys(counts).sort((a, b) => order.indexOf(a) - order.indexOf(b));
  if (keys.length === 0) return <span className="text-meta">공고에 적혀 있지 않아요</span>;
  return (
    <>
      {keys.map((key, index) => (
        // The separator sits outside the unbreakable part, so the line can wrap there.
        <Fragment key={key}>
          {index > 0 && ' · '}
          <span className="whitespace-nowrap">
            {labels[key] ?? key} <b className="font-mono text-xs font-medium">{formatShare(counts[key], total)}</b>
          </span>
        </Fragment>
      ))}
    </>
  );
}

/** What the postings of one 직무 (or of all) ask for and do. */
function ProfileCard({ profile, title }: { profile: HiringProfile; title: string }) {
  const technical = profile.skills.filter((skill) => skill.group !== SOFT_SKILL_GROUP).slice(0, SKILL_ROWS);
  const soft = profile.skills.filter((skill) => skill.group === SOFT_SKILL_GROUP);
  const tasks = profile.tasks ?? [];
  return (
    <section aria-labelledby="profile-heading" className="card grid grid-cols-1 gap-5">
      <div>
        <h2 id="profile-heading" className="section-title">
          {title}
        </h2>
        <p className="caption">
          열린 공고 {formatCount(profile.postings)}건 · 업체 {formatCount(profile.firms)}곳 · 전문연구요원 공고{' '}
          {formatCount(profile.senmun)}건
        </p>
      </div>

      <figure>
        <h3 className="mb-1.5 text-[13px] font-bold text-ink-2">요구하는 기술 역량</h3>
        {technical.length > 0 ? (
          <BarList bars={technical.map((skill) => ({ id: skill.name, label: skill.name, count: skill.count }))} unit="건" />
        ) : (
          <p className="text-[13px] text-meta">공고 본문에서 찾은 기술 역량이 없어요.</p>
        )}
        <figcaption className="caption mt-1.5">공고 본문을 읽은 {formatCount(profile.detailed)}건 중 언급한 공고 수</figcaption>
      </figure>

      {soft.length > 0 && (
        <div>
          <h3 className="mb-1.5 text-[13px] font-bold text-ink-2">함께 보는 연구 역량</h3>
          <ul className="flex flex-wrap gap-1.5">
            {soft.map((skill) => (
              <li key={skill.name} className="pill">
                {skill.name}
                <span className="chip-count">{formatCount(skill.count)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {tasks.length > 0 && (
        <figure>
          <h3 className="mb-1.5 text-[13px] font-bold text-ink-2">하는 일 (업무 유형)</h3>
          <BarList bars={tasks.map((task) => ({ id: task.name, label: task.name, count: task.count }))} unit="건" />
          <figcaption className="caption mt-1.5">
            담당업무가 적힌 {formatCount(profile.with_duties ?? 0)}건 중 · 한 공고가 여러 유형에 들 수 있어요
          </figcaption>
        </figure>
      )}

      <dl className="grid gap-1.5 border-t border-line pt-4 text-[13px]">
        <div className="flex gap-3">
          <dt className="w-9 flex-none text-meta">학력</dt>
          <dd className="text-ink-2">
            <Split counts={profile.education} labels={EDUCATION_LABELS} order={EDUCATION_ORDER} />
          </dd>
        </div>
        <div className="flex gap-3">
          <dt className="w-9 flex-none text-meta">경력</dt>
          <dd className="text-ink-2">
            <Split counts={profile.career} labels={CAREER_LABELS} order={CAREER_ORDER} />
          </dd>
        </div>
      </dl>
    </section>
  );
}

function searchKey(posting: JobPosting): string {
  return [
    posting.title,
    posting.company,
    posting.field,
    posting.location,
    ...posting.skills,
    ...(posting.tasks ?? []),
    ...posting.firms.map((firm) => firm.name),
  ]
    .filter(Boolean)
    .join('\n')
    .toLowerCase();
}

function PostingList({ data, role }: { data: HiringResponse; role: string }) {
  const [searchParams, setSearchParams] = useSearchParams();
  const senmunOnly = searchParams.get('senmun') === 'true';
  const listedOnly = searchParams.get('listed') === 'true';
  const showClosed = searchParams.get('closed') === 'true';
  const [term, setTerm] = useState('');
  const [shown, setShown] = useState(PAGE);
  const today = useMemo(() => todayInKorea(), []);

  const toggle = (key: string, on: boolean) => {
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (on) next.set(key, 'true');
        else next.delete(key);
        return next;
      },
      { replace: true },
    );
    setShown(PAGE);
  };

  const roleNames = useMemo(() => new Map(data.roles.map((item) => [item.id, item.name])), [data.roles]);
  const sourceNames = useMemo(() => new Map(data.sources.map((item) => [item.id, item.name])), [data.sources]);
  const indexed = useMemo(() => data.postings.map((posting) => ({ posting, key: searchKey(posting) })), [data.postings]);

  const needle = term.trim().toLowerCase();
  const visible = indexed
    .filter(({ posting, key }) => {
      if (!showClosed && !posting.open) return false;
      if (role && (posting.role ?? 'other') !== role) return false;
      if (senmunOnly && !posting.senmun) return false;
      if (listedOnly && posting.firms.length === 0) return false;
      return !needle || key.includes(needle);
    })
    .map(({ posting }) => posting);

  return (
    <section aria-labelledby="postings-heading" className="card">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <h2 id="postings-heading" className="section-title">
          {role ? `${roleNames.get(role) ?? role} 공고` : '공고 목록'}
        </h2>
        <span className="caption" aria-live="polite">
          {formatCount(visible.length)}건
        </span>
      </div>

      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        <label htmlFor="posting-search" className="visually-hidden">
          공고 제목, 업체, 역량으로 찾기
        </label>
        <div className="flex h-8 min-w-0 flex-1 basis-52 items-center gap-2 rounded-lg bg-canvas px-2.5 text-meta focus-within:outline-2 focus-within:outline-pen sm:max-w-72">
          <Search size={15} strokeWidth={1.75} aria-hidden="true" />
          <input
            id="posting-search"
            type="search"
            autoComplete="off"
            placeholder="제목, 업체, 역량"
            value={term}
            onChange={(event) => {
              setTerm(event.target.value);
              setShown(PAGE);
            }}
            className="h-full min-w-0 flex-1 bg-transparent text-[13.5px] text-ink placeholder:text-meta focus-visible:outline-none"
          />
        </div>
        <button type="button" className="chip" aria-pressed={senmunOnly} onClick={() => toggle('senmun', !senmunOnly)}>
          전문연구요원 공고만
        </button>
        <button type="button" className="chip" aria-pressed={listedOnly} onClick={() => toggle('listed', !listedOnly)}>
          명단 업체만
        </button>
        {data.stats.closed > 0 && (
          <button type="button" className="chip" aria-pressed={showClosed} onClick={() => toggle('closed', !showClosed)}>
            마감된 공고도
            <span className="chip-count">{formatCount(data.stats.closed)}</span>
          </button>
        )}
      </div>

      {visible.length === 0 ? (
        <EmptyState title="조건에 맞는 공고가 없어요" hint="직무나 필터를 바꿔 보세요." />
      ) : (
        <ul className="mt-2 divide-y divide-line">
          {visible.slice(0, shown).map((posting) => (
            <li key={posting.id}>
              <PostingCard
                posting={posting}
                roleName={roleNames.get(posting.role ?? 'other') ?? '기타'}
                sourceName={sourceNames.get(posting.source) ?? posting.source}
                today={today}
              />
            </li>
          ))}
        </ul>
      )}
      {visible.length > shown && (
        <div className="mt-2 flex justify-center">
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => setShown((count) => count + PAGE)}>
            더 보기 ({formatCount(visible.length - shown)}건 남음)
          </button>
        </div>
      )}
    </section>
  );
}

export default function Hiring() {
  const hiring = useAsync(() => getHiring());
  const [searchParams, setSearchParams] = useSearchParams();
  const data = hiring.data;
  const roleParam = searchParams.get('role') ?? '';
  // A stale link can name a 직무 nobody is hiring for now.
  const role = data?.stats.roles.some((item) => item.id === roleParam) ? roleParam : '';
  const profile = data ? (data.stats.roles.find((item) => item.id === role) ?? data.stats.overall) : null;

  const selectRole = (id: string) => {
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (id && id !== role) next.set('role', id);
        else next.delete('role');
        return next;
      },
      { replace: true },
    );
  };

  return (
    <div className="grid gap-4">
      <div className="header-row mb-1">
        <div className="page-header">
          <h1 className="page-title">채용 공고</h1>
          <p className="page-subtitle">명단 업체와 전문연구요원 채용관의 공고를 직무별로 모으고, 직무마다 무엇을 요구하는지 봐요</p>
        </div>
        <div className="button-row items-center">
          {data?.fetched_at && (
            <span className="caption whitespace-nowrap">
              마지막 수집 <b>{formatStamp(data.fetched_at)}</b> KST
            </span>
          )}
          {!STATIC_SITE && (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => {
                void getHiring(true);
                hiring.reload();
              }}
              disabled={hiring.status === 'loading'}
            >
              <RotateCw size={15} strokeWidth={1.75} aria-hidden="true" />
              새로고침
            </button>
          )}
        </div>
      </div>

      {hiring.status === 'loading' && (
        <div className="card">
          <LoadingState message="채용 공고를 불러오는 중..." />
        </div>
      )}
      {hiring.status === 'error' && (
        <div className="card">
          <ErrorState message={hiring.error ?? ''} onRetry={hiring.reload} />
        </div>
      )}

      {data && data.postings.length === 0 && (
        <div className="card">
          <EmptyState
            icon={<BriefcaseBusiness size={28} aria-hidden="true" />}
            title="아직 모은 채용 공고가 없어요"
            hint={
              STATIC_SITE
                ? '공고를 수집하면 여기에 나와요.'
                : '터미널에서 uv run firm-hiring crawl 을 실행한 뒤 새로고침해 주세요.'
            }
          />
        </div>
      )}

      {data && data.postings.length > 0 && profile && (
        <>
          <section aria-label="채용 공고 요약" className="card md:px-7 md:py-6">
            <dl className="grid grid-cols-2 gap-x-6 gap-y-5 md:grid-cols-4">
              <Tile label="열린 공고" value={formatCount(data.stats.open)} unit="건" />
              <Tile
                label="전문연구요원 공고"
                value={formatCount(data.stats.senmun)}
                unit="건"
                note={formatShare(data.stats.senmun, data.stats.open)}
              />
              <Tile label="공고를 낸 명단 업체" value={formatCount(data.stats.listed_firms)} unit="곳" />
              <Tile label="공고를 낸 업체" value={formatCount(data.stats.overall.firms)} unit="곳" note="명단 밖 업체 포함" />
            </dl>
          </section>

          <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)] lg:items-start">
            <section aria-labelledby="roles-heading" className="card">
              <div className="mb-2 flex items-baseline justify-between gap-3">
                <h2 id="roles-heading" className="section-title">
                  직무별 공고
                </h2>
                {role ? (
                  <button type="button" className="text-[13px] font-semibold text-ink-2 hover:text-ink" onClick={() => selectRole('')}>
                    전체 보기
                  </button>
                ) : (
                  <span className="caption">누르면 그 직무만</span>
                )}
              </div>
              <figure>
                <BarList
                  bars={data.stats.roles.map((item) => ({ id: item.id, label: item.name, count: item.postings }))}
                  unit="건"
                  selected={role}
                  onSelect={selectRole}
                />
                <figcaption className="caption mt-2">
                  <b>그림 1.</b> 직무별 열린 공고 수 · n = {formatCount(data.stats.open)} · 공고 제목과 본문의 낱말로 자동 분류
                </figcaption>
              </figure>
            </section>

            <ProfileCard
              profile={profile}
              title={role ? `${data.stats.roles.find((item) => item.id === role)?.name} 직무가 요구하는 것` : '전체 공고가 요구하는 것'}
            />
          </div>

          <PostingList key={role} data={data} role={role} />

          <aside className="card card-tight grid gap-1.5 text-[13px] leading-relaxed text-ink-2" aria-label="출처와 주의">
            <p>
              <b className="text-ink">출처</b>{' '}
              {data.sources.map((source, index) => (
                <span key={source.id}>
                  {index > 0 && ' · '}
                  {source.home ? (
                    <a className="link" href={source.home} target="_blank" rel="noopener noreferrer">
                      {source.name}
                    </a>
                  ) : (
                    source.name
                  )}{' '}
                  ({source.operator}
                  {source.fetched_at ? `, ${formatStamp(source.fetched_at)} 수집` : ', 아직 수집 전'})
                </span>
              ))}
            </p>
            <p>
              공고의 사실(제목, 업체, 기간, 조건)과 원문 링크만 옮기고, 직무·역량·업무 유형은 공고 문구의 낱말로 자동 분류한
              것이라 틀릴 수 있어요. 수집한 뒤 바뀌거나 마감된 공고가 있을 수 있으니 지원 전에 원문과 업체에서 확인하세요.
              담당자 이름과 연락처는 모으지 않아요.
            </p>
          </aside>
        </>
      )}
    </div>
  );
}
