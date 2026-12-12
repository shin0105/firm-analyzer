"""채용 공고: recent job postings of the firms on the 인원배정 list.

    sources.py   one class per job board: list pages, then a posting's own page
    text.py      HTML to lines, contact details removed, 담당업무/자격요건/우대사항 split
    roles.py     직무 and 역량 labels from job_roles.yml
    match.py     which firm on the list a posting belongs to
    store.py     firm_results/_hiring/postings.json, and the edition the site shows
    crawl.py     `firm-hiring`: crawl, stats, show

The boards and why these were chosen are in docs/HIRING.md. Posting text is scraped
third-party content: it stays in the git-ignored results folder, and only the facts
of a posting (title, firm, dates, labels, link) are served or exported.
"""
