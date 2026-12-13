import AiNotice from '../components/AiNotice';

const SECTION = 'grid gap-3';
const LIST = 'grid list-disc gap-2 pl-5 marker:text-faint [&_strong]:font-bold';

/** 이용 안내 및 면책 조항. The same text is in DISCLAIMER.md at the repository root. */
export default function About() {
  return (
    <div className="mx-auto grid max-w-[760px] gap-4">
      <header className="page-header mb-2">
        <h1 className="page-title">이용 안내 및 면책 조항</h1>
        <p className="page-subtitle">Firm Analyzer가 보여 주는 정보의 성격과 한계</p>
      </header>

      <AiNotice />

      <article className="card grid gap-8 text-[15px] leading-[1.75] md:px-8 md:py-7">
        <section className={SECTION} aria-labelledby="about-what">
          <h2 className="section-title" id="about-what">
            어떤 정보인가요
          </h2>
          <ul className={LIST}>
            <li>
              <strong>기업 명단</strong>은 병무청이 공개한 「전문연구요원 인원배정 현황」을 그대로 옮긴
              것입니다. 변환 과정에서 누락·오기가 생길 수 있으므로 원본 문서가 우선합니다.
            </li>
            <li>
              화면에는 <strong>가장 최근 명단에 있는 업체만</strong> 나옵니다. 예전 명단에는 있었지만 최근 명단에서 빠진
              업체는 따로 모아 이름에 취소선을 긋습니다. 두 명단의 업체 이름을 비교한 결과라서, 이름을 바꾼 업체가 빠진
              것으로 보일 수 있습니다.
            </li>
            <li>
              <strong>분야와 세부 분야</strong>는 이 도구가 정한 것입니다. 주력 제품이 AI면 의료·반도체·로봇 회사도 AI
              아래에 둡니다. <strong>사람인 업종</strong>은 사람인 채용 사이트의 업종 분류에 맞춰 붙인 것이며, 사람인이
              직접 매긴 값이 아닙니다.
            </li>
            <li>
              <strong>기업 요약과 세분류</strong>는 이 도구가 웹 검색으로 찾은 공개 자료를 AI
              언어 모델이 자동으로 요약·분류한 결과입니다. 사람이 검토하거나 기업이 확인한 내용이
              아닙니다.
            </li>
            <li>
              <strong>직원 수와 매출</strong>은 자세히 조사한 업체에만 있습니다. 사람인, 공시, 보도에 나온 가장 최근 값이고
              기준 시점을 함께 적습니다. 매출은 출처에 따라 회사만의 값(별도)이거나
              자회사를 합친 값(연결)입니다. 공개된 값이 없으면 비워 두며, 이런 업체는 직원 수나 매출로 거르면 나오지 않습니다.
              <strong> 파산·회생·거래정지</strong> 표시는 조사한 날까지 확인한 것만 담습니다.
            </li>
            <li>
              업체마다 <strong>병역일터</strong>(병무청의 병역지정업체 검색)로 가는 링크가 있습니다. 명단은 한 해에 한 번
              나오므로 지금 지정 상태는 병역일터에서 확인하세요. 회사 이름으로 찾기 때문에, 병역일터에 다른 이름으로 올라
              있으면 나오지 않을 수 있습니다.
            </li>
            <li>
              <strong>채용 공고</strong>는 병무청 병역일터의 전문연구요원 채용공고, 한국산업기술진흥협회 알앤디잡의
              공개 목록, 그리고 명단 업체가 자기 홈페이지에 둔 채용 페이지를 자동으로 읽어 온 것입니다. 공고의
              사실(제목, 업체, 기간, 조건)과 원문 링크만 옮기며, 담당자 이름과 연락처는 모으지 않습니다. 두 게시판의
              공고는 업체 이름을 명단의 이름과 맞춰 붙이므로 이름이 다르게 적힌 업체의 공고는 빠질 수 있습니다. 업체
              채용 페이지는 형식이 제각각이라 공고를 읽지 못한 곳이 있고, 그런 업체에는 채용 페이지로 가는 링크만
              둡니다. 화면 아래의 <strong>데이터 기준</strong>에 마지막으로 읽어 온 때가 나옵니다.
            </li>
            <li>
              <strong>직무, 역량, 업무 유형</strong>은 공고 제목과 본문에 나온 낱말을 정해 둔 목록과 맞춰 자동으로 붙인
              것입니다. AI 요약이 아니지만 틀릴 수 있고, 공고가 적지 않은 요구 사항은 집계에 들어가지 않습니다.
            </li>
            <li>각 요약 아래의 <strong>출처</strong> 목록에서 원문을 직접 확인할 수 있습니다.</li>
          </ul>
        </section>

        <section className={SECTION} aria-labelledby="about-limits">
          <h2 className="section-title" id="about-limits">
            한계와 주의 사항
          </h2>
          <ul className={LIST}>
            <li>AI는 사실이 아닌 내용을 그럴듯하게 만들어 내거나(환각), 이름이 비슷한 다른 기업의 정보를 섞을 수 있습니다.</li>
            <li>조사한 뒤에 바뀐 사업 내용과 조직 정보는 반영되지 않습니다.</li>
            <li>
              채용 공고는 읽어 온 뒤에 바뀌거나 마감될 수 있고, 두 게시판과 읽을 수 있었던 업체 채용 페이지에 없는
              공고는 나오지 않습니다. 업체 채용 페이지의 공고는 연구직이 아닌 직무도 포함하며, 전문연구요원으로 지원할
              수 있는지는 공고에 그렇게 적힌 경우에만 표시합니다. 지원 전에 공고 원문과 업체에서 직접 확인하세요.
            </li>
            <li>요약과 분류는 기업에 대한 평가·추천·순위가 아니며, 기업의 공식 입장을 대변하지 않습니다.</li>
            <li>전문연구요원 지정·편입 여부는 반드시 병무청과 해당 기업에 직접 확인하세요.</li>
          </ul>
        </section>

        <section className={SECTION} aria-labelledby="about-disclaimer">
          <h2 className="section-title" id="about-disclaimer">
            면책
          </h2>
          <p>
            이 도구와 그 결과물은 있는 그대로(&ldquo;as is&rdquo;) 제공되며, 정확성·완전성·최신성을
            보증하지 않습니다. 결과물을 근거로 한 판단과 그 결과에 대한 책임은 이용자에게 있습니다. 이
            프로젝트는 병무청 및 명단에 포함된 어떤 기업과도 관련이 없습니다.
          </p>
        </section>

        <section className={SECTION} aria-labelledby="about-corrections">
          <h2 className="section-title" id="about-corrections">
            정정·삭제 요청
          </h2>
          <p>
            기업 관계자로서 잘못된 내용의 정정이나 삭제를 원하시면 이 서비스를 운영하는 사람에게
            알려 주세요. 오픈소스 저장소에 관한 요청은 GitHub 이슈로 남겨 주시면 됩니다. 운영자는
            해당 기업의 결과 폴더를 삭제하는 것으로 즉시 반영할 수 있습니다.
          </p>
        </section>
      </article>
    </div>
  );
}
