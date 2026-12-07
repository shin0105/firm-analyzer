import type { CategorySummary } from './types';

interface CategoryLook {
  label: string;
  /** A colour token: the three specialised areas carry colour, the broad last one stays gray. */
  tone: string;
  order: number;
}

/**
 * How the `config.yml` categories read in the UI; they are also the areas of
 * `fields` in `taxonomy.yml`, under the same names. Ids not listed here keep
 * their config name and colour and sort before the last area.
 */
const LOOKS: Record<string, CategoryLook> = {
  ai_ml: { label: 'AI·소프트웨어', tone: 'var(--color-cat-ai)', order: 0 },
  healthcare: { label: '바이오·헬스케어', tone: 'var(--color-cat-bio)', order: 1 },
  finance: { label: '금융·핀테크', tone: 'var(--color-cat-fin)', order: 2 },
  general: { label: '제조·산업·기타', tone: 'var(--color-cat-gen)', order: 99 },
};

export interface CategoryView extends CategorySummary {
  label: string;
  tone: string;
}

export function categoryLabel(id: string, fallback?: string): string {
  return LOOKS[id]?.label ?? fallback ?? id;
}

export function categoryTone(id: string, fallback = 'var(--color-faint)'): string {
  return LOOKS[id]?.tone ?? fallback;
}

/** Categories with their UI label and colour, specialised ones first and the broad one last. */
export function categoryViews(categories: CategorySummary[]): CategoryView[] {
  return categories
    .map((category, index) => ({
      view: {
        ...category,
        label: categoryLabel(category.id, category.name),
        tone: categoryTone(category.id, category.color),
      },
      order: LOOKS[category.id]?.order ?? 50 + index,
    }))
    .sort((a, b) => a.order - b.order)
    .map(({ view }) => view);
}
