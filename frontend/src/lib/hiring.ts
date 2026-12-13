import type { CareersPage, JobPosting } from './types';

/** `career` and `education` ids of a posting, as shown (`hiring/model.py`). */
export const CAREER_LABELS: Record<string, string> = {
  new: '신입',
  experienced: '경력',
  both: '신입·경력',
  any: '경력 무관',
};

export const EDUCATION_LABELS: Record<string, string> = {
  any: '학력 무관',
  high_school: '고졸 이상',
  associate: '전문학사 이상',
  bachelor: '학사 이상',
  master: '석사 이상',
  doctor: '박사',
};

/** Lowest degree first: the order the split is read in. */
export const EDUCATION_ORDER = ['any', 'high_school', 'associate', 'bachelor', 'master', 'doctor'];
export const CAREER_ORDER = ['new', 'both', 'any', 'experienced'];

/** Skills about how one works, not what one knows: shown apart from the technical ones. */
export const SOFT_SKILL_GROUP = '연구 역량';

/** "2026-12-12T23:16:10+09:00" as "2026-12-12 23:16"; a plain day stays a day. */
export function formatStamp(iso: string | null | undefined): string {
  if (!iso) return '';
  const match = /^(\d{4}-\d{2}-\d{2})(?:T(\d{2}:\d{2}))?/.exec(iso);
  if (!match) return iso;
  return match[2] ? `${match[1]} ${match[2]}` : match[1];
}

/** Today in Korea as YYYY-MM-DD: closing dates are Korean dates. */
export function todayInKorea(now: Date = new Date()): string {
  return new Date(now.getTime() + 9 * 3600 * 1000).toISOString().slice(0, 10);
}

/** Days from `today` to `date`, both YYYY-MM-DD. */
export function daysUntil(date: string, today: string): number {
  return Math.round((Date.parse(`${date}T00:00:00Z`) - Date.parse(`${today}T00:00:00Z`)) / 86_400_000);
}

/** "~2027-01-31 · D-50", "상시", or "마감" for a posting that left its board. */
export function closingText(posting: JobPosting, today: string): string {
  if (!posting.open) return '마감';
  if (!posting.closes) return '상시·마감일 없음';
  const days = daysUntil(posting.closes, today);
  if (days < 0) return `~${posting.closes}`;
  return `~${posting.closes} · ${days === 0 ? 'D-day' : `D-${days}`}`;
}

/** The facts of a posting on one line, without the ones it does not state. */
export function postingFacts(posting: JobPosting): string[] {
  return [
    posting.education ? (EDUCATION_LABELS[posting.education] ?? posting.education) : '',
    posting.career ? (CAREER_LABELS[posting.career] ?? posting.career) : '',
    posting.salary ?? '',
    posting.location ?? '',
  ].filter(Boolean);
}

/** Whether a posting carries its own sentences (the local app; the public snapshot leaves them out). */
export function hasText(posting: JobPosting): boolean {
  return Boolean(posting.duties?.length || posting.requirements?.length || posting.preferred?.length);
}

/** The careers page found for one firm page, if any. */
export function careersPageOf(pages: CareersPage[] | undefined, categoryId: string, name: string): CareersPage | undefined {
  return pages?.find((page) => page.firms.some((firm) => firm.name === name && firm.category_id === categoryId));
}

/** "https://career.example.com/ko/home" as "career.example.com": enough to see where a link leads. */
export function hostOf(url: string): string {
  try {
    return new URL(url).host.replace(/^www\./, '');
  } catch {
    return url;
  }
}

/** Open postings of one firm page. */
export function postingsOf(postings: JobPosting[], categoryId: string, name: string): JobPosting[] {
  return postings.filter((posting) =>
    posting.firms.some((firm) => firm.name === name && (firm.category_id === categoryId || firm.category_id === null)),
  );
}
