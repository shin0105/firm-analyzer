# 면책 조항 / Disclaimer

## 한국어

### AI 생성 콘텐츠

Firm Analyzer가 만드는 **기업 요약과 세분류는 AI 언어 모델이 공개 웹 검색 결과를 바탕으로 자동 생성한 참고 자료**입니다.

- 사람이 검토하거나 해당 기업이 확인한 내용이 아닙니다.
- 사실과 다른 내용(이른바 환각), 오래된 정보, 이름이 비슷한 다른 기업의 정보가 섞여 있을 수 있습니다.
- 기업에 대한 평가·추천·순위가 아니며, 기업의 공식 입장을 대변하지 않습니다.
- 지원, 채용, 투자, 전문연구요원 편입 등 중요한 결정 전에는 반드시 기업의 공식 채널과 병무청에서 직접 확인하세요.

직원 수와 매출은 사람인, 공시, 보도에 나온 값에 기준 시점을 붙인 것이고, 공개된 값이 없으면 비워 둡니다. 매출은 출처에 따라 별도 기준이거나 연결 기준입니다. 파산·회생·거래정지 표시는 조사한 날까지 확인한 것만 담습니다.

각 요약 파일(`summary.md`)과 화면, CSV 내보내기에는 이 사실을 알리는 표시가 붙으며, 요약 아래에는 근거가 된 검색 결과의 출처가 나열됩니다.

### 기업 명단

`data/`의 명단은 병무청이 공개한 「전문연구요원 인원배정 현황」 PDF를 변환한 것입니다. 변환 과정에서 누락이나 오기가 생길 수 있으므로 원본 문서가 우선합니다. 최근 명단에서 빠졌다는 표시는 두 해의 업체 이름을 비교한 결과라서, 이름을 바꾼 업체가 빠진 것으로 보일 수 있습니다. 명단은 한 해에 한 번 나오므로, 화면은 업체마다 병무청의 병역지정업체 검색인 [병역일터](https://work.mma.go.kr)로 연결합니다. 지금 지정 상태는 그곳에서 확인하세요. 이 프로젝트는 병무청 및 명단에 포함된 어떤 기업과도 관련이 없습니다.

### 채용 공고

채용 공고는 병무청 [병역일터](https://work.mma.go.kr)의 전문연구요원 채용공고, 한국산업기술진흥협회 [알앤디잡](https://www.rndjob.or.kr)의 공개 목록, 그리고 명단 업체가 자기 홈페이지에 둔 채용 페이지를 자동으로 읽어 온 것입니다. 업체 채용 페이지는 각 사이트의 `robots.txt`를 따라 https로만 읽으며, 공고를 읽지 못한 업체에는 채용 페이지 링크만 둡니다.

- 공고의 사실(제목, 업체, 기간, 조건)과 원문 링크를 옮깁니다. 담당자 이름, 전화번호, 이메일은 모으지 않습니다.
- 읽어 온 뒤에 바뀌거나 마감된 공고가 있을 수 있습니다. 화면의 「데이터 기준」에 마지막으로 읽어 온 때가 나옵니다. 지원 전에 공고 원문과 업체에서 직접 확인하세요.
- 공고의 업체 이름을 명단의 이름과 맞춰 붙이므로, 다른 업체의 공고가 붙거나 빠질 수 있습니다.
- 직무, 역량, 업무 유형은 공고 문구의 낱말로 자동 분류한 것이며 AI 요약이 아닙니다. 틀릴 수 있습니다.
- 이 프로젝트는 두 사이트와 관련이 없습니다.

### 보증의 부인

이 소프트웨어와 그 결과물은 있는 그대로(“as is”) 제공되며, 정확성·완전성·최신성·특정 목적 적합성을 포함한 어떠한 보증도 하지 않습니다. 결과물을 근거로 한 판단과 그로 인한 결과에 대한 책임은 이용자에게 있습니다. 자세한 내용은 [LICENSE](LICENSE)를 참고하세요.

### 운영자의 책임

이 도구를 직접 실행하거나 결과를 공개하는 사람(운영자)은 다음을 지켜야 합니다.

- 생성된 결과를 다른 사람에게 보여 줄 때 AI 생성 표시를 제거하지 마세요.
- `raw_search.json`에는 검색으로 수집한 웹 페이지 원문이 들어 있어 개인정보나 타인의 저작물이 포함될 수 있습니다. 공개 저장소나 공개 데이터베이스에 올리지 마세요. (`firm_results/`는 기본적으로 Git에서 제외됩니다.)
- 결과를 공개 서비스로 제공한다면, 기업이 정정·삭제를 요청할 수 있는 연락 수단을 마련하고 요청을 받으면 해당 기업의 결과 폴더를 삭제하세요.
- 사용하는 검색 API와 AI 제공자의 이용 약관을 따르세요.
- 채용 공고를 수집해 공개한다면 각 게시판과 채용 플랫폼의 이용 약관과 `robots.txt`를 직접 확인하세요. 기본 설정은 공고 본문을 공개하지 않습니다([docs/HIRING.md](docs/HIRING.md)).

### 정정·삭제 요청

이 저장소에는 특정 기업에 대한 AI 생성 결과가 포함되어 있지 않습니다. 이 도구로 만든 결과를 공개한 개별 서비스에 관한 요청은 해당 서비스 운영자에게 해 주세요. 저장소 자체에 관한 문의는 GitHub 이슈로 남겨 주세요.

---

## English

### AI-generated content

The **firm summaries and classifications produced by Firm Analyzer are generated automatically by an AI language model from public web search results, for reference only.**

- They are not reviewed by a person or confirmed by the companies concerned.
- They may contain fabricated statements ("hallucinations"), outdated information, or information about a different company with a similar name.
- They are not ratings, recommendations or rankings, and do not represent any company's official position.
- Before any important decision (applying, hiring, investing, or military alternative-service placement), verify with the company's official channels and the Military Manpower Administration (병무청).

Headcounts and revenue come from 사람인, filings and news, each with its date, and are left empty when nobody publishes them. Bankruptcy, rehabilitation and trading-halt labels cover only what was found on the day of research.

Every `summary.md`, every screen that shows a summary, and every CSV export carries a label saying so, and each summary lists the search results it was based on.

### Firm lists

The lists in `data/` are conversions of the 「전문연구요원 인원배정 현황」 PDFs published by the Military Manpower Administration. Conversion can introduce omissions or errors; the original documents take precedence. A firm is marked as dropped from the newest list by comparing names, so a firm that changed its name can appear to have left. The list is published once a year, so each firm links to [병역일터](https://work.mma.go.kr), the Administration's own search of designated firms: check a firm's current status there. This project is not affiliated with the Military Manpower Administration or with any company on the lists.

### Job postings

Job postings are read automatically from the public listings of [병역일터](https://work.mma.go.kr) (the Military Manpower Administration's board for designated firms) and [알앤디잡](https://www.rndjob.or.kr) (run by the Korea Industrial Technology Association), and from the careers pages the listed firms keep on their own websites. A firm's careers page is read over https only and under its site's `robots.txt`; where no posting could be read, the firm gets a link to its careers page only.

- A posting's facts (title, firm, dates, conditions) and a link to the original are carried over. Contact names, phone numbers and e-mail addresses are not collected.
- A posting may have changed or closed since it was read. Each page shows when the data was last read (「데이터 기준」). Check the original posting and the firm before applying.
- Postings are joined to listed firms by name, so a posting can be attached to the wrong firm or missed.
- 직무, 역량 and 업무 유형 labels are keyword matches on the posting's words, not AI summaries. They can be wrong.
- This project is not affiliated with either site.

### No warranty

This software and its output are provided "as is", without warranty of any kind, including accuracy, completeness, timeliness or fitness for a particular purpose. You are responsible for any decision you make based on the output. See [LICENSE](LICENSE).

### Operator responsibilities

If you run this tool or publish its output:

- Do not remove the AI-generated label when showing results to others.
- `raw_search.json` holds the text of scraped web pages and can contain personal data or third-party copyrighted material. Do not upload it to a public repository or a publicly readable database. (`firm_results/` is excluded from Git by default.)
- If you publish results as a service, give companies a way to request corrections or removal, and delete that company's result folder when asked.
- Follow the terms of service of the search API and AI providers you use.
- If you crawl job postings and publish them, check the terms and `robots.txt` of each board and recruiting platform yourself. By default the postings' own text is not published ([docs/HIRING.md](docs/HIRING.md)).

### Correction and removal requests

This repository contains no AI-generated output about specific companies. For a service that publishes output made with this tool, contact that service's operator. For the repository itself, open a GitHub issue.
