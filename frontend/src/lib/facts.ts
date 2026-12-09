import type { AlertKind, FirmListItem } from './types';

/** A band of a figure the list can be narrowed to. `to` is left out of the band. */
export interface Band {
  id: string;
  label: string;
  from: number;
  to: number;
}

export const STAFF_BANDS: Band[] = [
  { id: 'under30', label: '30명 미만', from: 0, to: 30 },
  { id: '30to99', label: '30~99명', from: 30, to: 100 },
  { id: '100to299', label: '100~299명', from: 100, to: 300 },
  { id: 'from300', label: '300명 이상', from: 300, to: Infinity },
];

/** In 억원. */
export const REVENUE_BANDS: Band[] = [
  { id: 'under10', label: '10억 미만', from: 0, to: 10 },
  { id: '10to99', label: '10억~100억', from: 10, to: 100 },
  { id: '100to999', label: '100억~1,000억', from: 100, to: 1000 },
  { id: 'from1000', label: '1,000억 이상', from: 1000, to: Infinity },
];

/** The band a figure falls in; null when nobody publishes the figure. */
export function bandOf(bands: Band[], value: number | null | undefined): string | null {
  if (value === null || value === undefined) return null;
  return bands.find((band) => value >= band.from && value < band.to)?.id ?? null;
}

export const ALERT_LABELS: Record<AlertKind, string> = {
  bankruptcy: '파산 선고',
  rehabilitation: '회생절차',
  trading_halt: '주식 거래정지',
};

export const alertLabel = (kind: string): string => ALERT_LABELS[kind as AlertKind] ?? kind;

export const hasAlert = (firm: FirmListItem): boolean => Boolean(firm.alerts?.length);

/** 33266 (억원) as "3조 3,266억원", 0.35 as "3,500만원". */
export function formatEok(eok: number): string {
  if (eok < 1) return `${Math.round(eok * 10000).toLocaleString('ko-KR')}만원`;
  const whole = Math.floor(eok);
  const jo = Math.floor(whole / 10000);
  if (jo > 0) {
    const rest = whole % 10000;
    return rest ? `${jo}조 ${rest.toLocaleString('ko-KR')}억원` : `${jo}조원`;
  }
  // A decimal only says something about a small figure.
  return `${(eok < 100 ? Math.round(eok * 10) / 10 : Math.round(eok)).toLocaleString('ko-KR')}억원`;
}

const LEGAL_FORM = /\(주\)|\(유\)|\(재\)|\(사\)|주식회사|유한책임회사|유한회사/g;
/** A lab's own name in front of the legal form: "Tmax R&D Center (주)티맥스소프트 연구소". */
const LAB_FIRST = /center|lab\b/i;
const LAB_WORDS = /(?:기업)?부설연구소|R&D\s*(?:센터|center)|연구소$/gi;

/**
 * The company in a row of the list, which names its lab: "어보브반도체(주) 서울연구소" is 어보브반도체.
 * 병역일터 matches a part of the name letter by letter, and spaces lab names differently, so only
 * the company's own name finds the firm. A university's institutes are told apart by the whole name.
 */
export function companyName(listed: string): string {
  const name = listed.normalize('NFKC').trim();
  if (/대학교|대학원|과학기술원/.test(name)) return name;
  const [before, ...after] = name.split(LEGAL_FORM).map((part) => part.trim());
  if (after.length === 0) {
    // "일동 R&D 센터" is 일동. "AI Agent Lab 연구소" and "AX연구소" name no company.
    const bare = name.replace(LAB_WORDS, ' ').trim();
    if (bare.length < 3 && /^[\x20-\x7e]*$/.test(bare)) return name;
    return /^[\x21-\x7e]+ /.test(bare) ? bare : bare.split(/\s+/)[0];
  }
  const rest = after.join(' ').trim();
  const part = before && !LAB_FIRST.test(before) ? before : rest || before;
  const first = part
    .replace(/^(?:농업회사법인|농업법인)\s*/, '')
    .replace(/\(.*$/, '')
    .trim()
    .split(/\s+/)[0];
  return first.replace(/(.{2,}?)(?:기업)?부설.*$/, '$1').replace(/(건축사사무소).*$/, '$1') || name;
}

/** 병역일터's search for designated 전문연구요원 firms, filled in with the company. */
export function mmaSearchUrl(listed: string): string {
  const query = new URLSearchParams({
    eopjong_gbcd: '2',
    eopche_nm: companyName(listed),
    pageIndex: '1',
    menu_id: 'm_m6_1',
  });
  return `https://work.mma.go.kr/caisBYIS/search/byjjecgeomsaek.do?${query}`;
}
