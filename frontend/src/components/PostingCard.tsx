import { Link } from 'react-router-dom';
import { ArrowUpRight } from 'lucide-react';
import { closingText, hasText, postingFacts } from '../lib/hiring';
import type { JobPosting } from '../lib/types';
import { cx } from '../lib/format';

const SECTIONS: { key: 'duties' | 'requirements' | 'preferred'; label: string }[] = [
  { key: 'duties', label: '담당업무' },
  { key: 'requirements', label: '자격요건' },
  { key: 'preferred', label: '우대사항' },
];

/**
 * One job posting: what it is, what it asks for, and the way to the original.
 * The posting's own sentences are shown where the data has them (the local app);
 * the public snapshot carries the facts and labels only.
 */
export default function PostingCard({
  posting,
  roleName,
  sourceName,
  today,
  showFirm = true,
}: {
  posting: JobPosting;
  roleName: string;
  sourceName: string;
  today: string;
  /** Off on a firm's own page, where the firm is already the heading. */
  showFirm?: boolean;
}) {
  const facts = postingFacts(posting);
  const page = posting.firms.find((firm) => firm.category_id);
  const tasks = posting.tasks ?? [];
  return (
    <article className={cx('grid gap-2 py-3.5', !posting.open && 'opacity-60')}>
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="pill">{roleName}</span>
        {posting.senmun && <span className="pill bg-pen-tint font-bold text-pen">전문연구요원</span>}
        {!posting.open && <span className="pill pill-dropped">마감</span>}
        <span className="caption ml-auto whitespace-nowrap">{closingText(posting, today)}</span>
      </div>

      <h3 className="text-[15px] leading-snug font-bold [overflow-wrap:anywhere]">
        <a className="hover:underline" href={posting.url} target="_blank" rel="noopener noreferrer">
          {posting.title}
          <ArrowUpRight className="ml-0.5 inline align-[-2px] text-meta" size={15} strokeWidth={2} aria-hidden="true" />
          <span className="visually-hidden"> ({sourceName}에서 새 창으로 열기)</span>
        </a>
      </h3>

      <p className="text-[13px] text-ink-2 [overflow-wrap:anywhere]">
        {showFirm &&
          (page ? (
            <Link
              className="link font-medium"
              to={`/summary?q=${encodeURIComponent(page.name)}`}
              state={{ openFirm: { categoryId: page.category_id, name: page.name, address: '' } }}
            >
              {posting.company}
            </Link>
          ) : (
            <span className="font-medium text-ink">{posting.company}</span>
          ))}
        {showFirm && facts.length > 0 && ' · '}
        {facts.join(' · ')}
      </p>

      {(posting.skills.length > 0 || tasks.length > 0) && (
        <dl className="grid gap-1 text-[12.5px]">
          {posting.skills.length > 0 && (
            <div className="flex gap-2">
              <dt className="flex-none text-meta">역량</dt>
              <dd className="text-ink-2">{posting.skills.join(' · ')}</dd>
            </div>
          )}
          {tasks.length > 0 && (
            <div className="flex gap-2">
              <dt className="flex-none text-meta">업무</dt>
              <dd className="text-ink-2">{tasks.join(' · ')}</dd>
            </div>
          )}
        </dl>
      )}

      {hasText(posting) && (
        <details className="group text-[13px]">
          <summary className="cursor-pointer text-meta select-none hover:text-ink">공고 내용 보기</summary>
          <div className="mt-2 grid gap-3 rounded-xl bg-canvas px-4 py-3">
            {SECTIONS.map(({ key, label }) => {
              const lines = posting[key] ?? [];
              if (lines.length === 0) return null;
              return (
                <section key={key}>
                  <h4 className="text-xs font-bold text-ink-2">{label}</h4>
                  <ul className="mt-1 grid list-disc gap-0.5 pl-4 marker:text-faint">
                    {lines.map((line) => (
                      <li key={line}>{line}</li>
                    ))}
                  </ul>
                </section>
              );
            })}
          </div>
        </details>
      )}

      <p className="caption">
        {sourceName}
        {posting.posted && ` · 등록 ${posting.posted}`}
        {posting.headcount && ` · ${posting.headcount}`}
      </p>
    </article>
  );
}
