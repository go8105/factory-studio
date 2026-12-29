// PD-01 PLM 개요 — 설계 상태 한 장 (DSN-24 §5).
// 아무것도 저장하지 않는다. 숫자는 볼 때마다 다시 센다.
import { Link } from "react-router-dom";
import {
  EmptyState,
  ErrorNotice,
  Loading,
  PageTitle,
  StatTile,
} from "../shared/components";
import { MODULE_OFF, moduleOff, useLists, type PlmOverview } from "./common";

export function Overview() {
  const { data, error, reload } = useLists<[PlmOverview]>(["/overview"]);
  const found = data?.[0];

  if (moduleOff(error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );

  return (
    <div className="page">
      <PageTitle
        id="PD-01"
        title="PLM 개요"
        subtitle="설계 품목·변경·개발이 지금 어디에 있는지 한 장으로 봅니다"
        help="plm/pd-01"
      />
      <ErrorNotice error={error} retry={reload} />
      {!found ? (
        !error && <Loading />
      ) : (
        <>
          <section className="section-block" aria-label="설계 자산">
            <div className="section-heading">
              <h2>설계 자산</h2>
            </div>
            <div className="kpi-grid">
              <StatTile
                label="설계 품목"
                value={String(found.partCount)}
                unit="개"
                note="사용 중인 부품 번호"
              />
              <StatTile
                label="배포 리비전"
                value={String(found.releasedCount)}
                unit="건"
                note={`이달 ${found.releasedThisMonth}건 배포`}
              />
              <StatTile
                label="작업 중·검토"
                value={String(found.draftCount)}
                unit="건"
                note="아직 밖으로 나가지 않습니다"
              />
              <StatTile
                label="도면·문서"
                value={String(found.documentCount)}
                unit="건"
                note="메타데이터만 — 파일은 없습니다"
              />
            </div>
          </section>

          <section className="section-block" aria-label="설계 변경">
            <div className="section-heading">
              <h2>설계 변경</h2>
            </div>
            <div className="kpi-grid">
              <StatTile
                label="열린 요청"
                value={String(found.openEcrCount)}
                unit="건"
                note="아직 수락도 반려도 안 했습니다"
                to="/plm/change-requests"
              />
              <StatTile
                label="진행 중 지시"
                value={String(found.openEcoCount)}
                unit="건"
                note={`이달 ${found.releasedEcoThisMonth}건 배포`}
                to="/plm/changes"
              />
              <StatTile
                label="배포 기다리는 지시"
                value={String(found.waitingEcos.length)}
                unit="건"
                note="승인까지 끝났습니다"
              />
            </div>
            {found.waitingEcos.length > 0 && (
              <ul>
                {found.waitingEcos.map((eco) => (
                  <li key={eco.ecoNo}>
                    <Link to="/plm/changes">{eco.ecoNo}</Link> {eco.title} ·
                    대상 {eco.itemCount}건
                    {eco.effectiveOn && ` · 적용 ${eco.effectiveOn}`}
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="section-block" aria-label="개발·원가">
            <div className="section-heading">
              <h2>개발·원가</h2>
            </div>
            <div className="kpi-grid">
              <StatTile
                label="진행 프로젝트"
                value={String(found.activeProjectCount)}
                unit="건"
                note="보류·완료는 빼고 셉니다"
                to="/plm/projects"
              />
              <StatTile
                label="계획일 지난 게이트"
                value={String(found.overdueGateCount)}
                unit="건"
                note="아직 열려 있습니다"
              />
              <StatTile
                label="확정 원가"
                value={String(found.confirmedCostCount)}
                unit="건"
                note="리비전당 하나입니다"
                to="/plm/costs"
              />
            </div>
          </section>

          <p className="muted">
            배포한 리비전은 MES·ERP·WMS·QMS가{" "}
            <Link to="/plm/takeaway">가져가기 현황</Link>에서 어디까지
            반영했는지 볼 수 있습니다. PLM은 다른 솔루션에 쓰지 않습니다 — 각자
            가져갑니다.
          </p>
        </>
      )}
    </div>
  );
}
