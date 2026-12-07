import type { FirmListItem, RosterStatus, Taxonomy } from './types';

/** A sub-field of the viewer's tree, with where it belongs. */
export interface SubField {
  id: string;
  name: string;
  note?: string;
  group: string;
  /** Position across all areas, in `taxonomy.yml` order. */
  order: number;
}

/** Every sub-field by id; empty for a taxonomy without the `fields` axis. */
export function subFields(taxonomy: Taxonomy | null | undefined): Map<string, SubField> {
  const subs = new Map<string, SubField>();
  for (const group of taxonomy?.fields ?? []) {
    for (const sub of group.subs ?? []) {
      subs.set(sub.id, { id: sub.id, name: sub.name, note: sub.note, group: group.id, order: subs.size });
    }
  }
  return subs;
}

/** Firms under one heading of the list. */
export interface FirmGroup {
  key: string;
  categoryId: string;
  /** Null for firms that have no labels yet. */
  sub: SubField | null;
  firms: FirmListItem[];
}

/**
 * The list under sub-field headings: areas in the order of `categoryIds`, their
 * sub-fields in taxonomy order, and the firms without labels after all of them.
 */
export function groupByField(
  firms: FirmListItem[],
  categoryIds: string[],
  subs: Map<string, SubField>,
): FirmGroup[] {
  const groups = new Map<string, FirmGroup>();
  for (const firm of firms) {
    const sub = (firm.field_sub && subs.get(firm.field_sub)) || null;
    const key = `${firm.category_id}/${sub?.id ?? ''}`;
    const group = groups.get(key);
    if (group) group.firms.push(firm);
    else groups.set(key, { key, categoryId: firm.category_id, sub, firms: [firm] });
  }
  const area = (group: FirmGroup) => categoryIds.indexOf(group.categoryId);
  return [...groups.values()].sort(
    (a, b) =>
      Number(!a.sub) - Number(!b.sub) || area(a) - area(b) || (a.sub?.order ?? 0) - (b.sub?.order ?? 0),
  );
}

/** "중소기업 · 3명 배정", from the active list's row. */
export function rosterLine(roster: RosterStatus | null | undefined): string {
  if (roster?.status !== 'listed') return '';
  const seats = roster.seats && /^\d+$/.test(roster.seats) ? `${roster.seats}명 배정` : roster.seats;
  return [roster.kind, seats].filter(Boolean).join(' · ');
}
