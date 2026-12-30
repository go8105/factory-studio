// CR-01 영업 대시보드 — 이번 달 파이프라인과 **기다리는 일** (DSN-25 F16·F52).
// 모두 조회 계산이다. 저장하는 숫자가 없어 실적표와 어긋날 일이 없다.
// ERP가 꺼져 있으면 '수주가 없다'가 아니라 **'모른다'** 고 적는다.
import { Link } from "react-router-dom";
import {
  DataTable,
  EmptyState,
  ErrorNotice,
  Loading,
  PageTitle,
  StatTile,
  type Column,
} from "../shared/components";
import {
  MODULE_OFF,
  STAGE_LABEL,
  moduleOff,
  time,
  useLists,
  won,
  type Stage,
} from "./common";
import { ACTIVITY_LABEL, type ActivityKind } from "./common";

type Suggestion = {
  orderNo: string;
  orderedOn: string;
  amount: string;
  partnerCode: string;
  partnerName: string;
  oppId: number;
  oppNo: string;
  oppTitle: string;
  oppAmount: string;
  stage: Stage;
  /** 견적 요청으로 이어진 수주인지, 거래처만 보고 고른 것인지. */
  certain: boolean;
};
type Dashboard = {
  today: string;
  month: string;
  pipeline: {
    openCount: number;
    openAmount: string;
    weighted: string;
    wonAmount: string;
  };
  openLeads: number;
  openTasks: number;
  lateTasks: number;
  openInquiries: number;
  staleOpps: number;
  staleDays: number;
  unlinkedAccounts: number;
  erpOff: boolean;
  wonSuggestions: Suggestion[];
  recent: {
    kind: ActivityKind;
    subject: string;
    occurredAt: string;
    repName: string | null;
    target: string | null;
  }[];
};

export function Dashboard() {
  const { data, error, reload } = useLists<[Dashboard]>(["/dashboard"]);
  const found = data?.[0];

  if (moduleOff(error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );

  const columns: Column<Suggestion & { id: string }>[] = [
    { key: "orderNo", label: "ERP 수주" },
    { key: "orderedOn", label: "수주일" },
    {
      key: "partnerName",
      label: "거래처",
      render: (r) => `${r.partnerCode} ${r.partnerName}`,
    },
    { key: "amount", label: "수주 금액", render: (r) => won(r.amount) },
    {
      key: "oppTitle",
      label: "이 기회 같습니다",
      render: (r) => (
        <Link to={`/crm/opportunities?open=${r.oppId}`}>
          {r.oppNo} {r.oppTitle}
        </Link>
      ),
    },
    { key: "stage", label: "단계", render: (r) => STAGE_LABEL[r.stage] },
    {
      key: "certain",
      label: "근거",
      wrap: true,
      render: (r) =>
        r.certain ? "견적 요청에서 이어짐" : "거래처가 같아 골랐습니다",
    },
  ];

  return (
    <div className="page">
      <PageTitle
        id="CR-01"
        title="영업 대시보드"
        subtitle="이번 달 파이프라인과 기다리는 일"
        help="crm/cr-01"
      />
      <ErrorNotice error={error} retry={reload} />
      {!found ? (
        !error && <Loading />
      ) : (
        <>
          <section
            className="stat-row"
            aria-label={`${found.month} 파이프라인`}
          >
            <StatTile
              label="열린 기회"
              value={`${found.pipeline.openCount}건`}
              note={`${found.month} 예상 마감`}
            />
            <StatTile
              label="파이프라인 금액"
              value={won(found.pipeline.openAmount)}
              note="닫힌 기회는 빠집니다"
            />
            <StatTile
              label="예측"
              value={won(found.pipeline.weighted)}
              note="금액 × 확률"
            />
            <StatTile
              label="이번 달 수주"
              value={won(found.pipeline.wonAmount)}
              note="예상 마감월 기준"
            />
          </section>

          <section className="stat-row" aria-label="기다리는 일">
            <StatTile
              label="남은 할 일"
              value={`${found.openTasks}건`}
              note={
                found.lateTasks
                  ? `기한 지난 것 ${found.lateTasks}건`
                  : "기한 지난 것 없음"
              }
            />
            <StatTile
              label="답 없는 문의"
              value={`${found.openInquiries}건`}
              note="접수 상태"
            />
            <StatTile
              label="정체 기회"
              value={`${found.staleOpps}건`}
              note={`${found.staleDays}일 넘게 같은 단계`}
            />
            <StatTile
              label="열린 잠재 고객"
              value={`${found.openLeads}건`}
              note="신규·접촉·자격 확인"
            />
          </section>

          {found.unlinkedAccounts > 0 && (
            <p className="muted" role="note">
              ERP 거래처가 아직 없는 고객사가{" "}
              <strong>{found.unlinkedAccounts}곳</strong> 있습니다. 거래가
              시작되면 ERP에서 <strong>"CRM에서 가져오기"</strong>로 거래처를
              만들고, <Link to="/crm/accounts">고객사</Link>에서 코드를
              잇습니다.
            </p>
          )}

          <section className="section-block" aria-label="수주 확인 제안">
            <div className="section-heading">
              <h2>수주 확인 제안 {found.wonSuggestions.length}</h2>
            </div>
            <p className="muted">
              ERP에 수주가 잡혔는데 기회는 아직 열려 있습니다.{" "}
              <strong>여기서 수주 처리를 하지는 않습니다</strong> — 기회를 열어
              수주 번호를 확인하고 사람이 처리합니다.
            </p>
            {found.erpOff ? (
              <p className="muted">
                ERP를 사용하지 않아 <strong>수주를 모릅니다</strong>. 내
                공간에서 켤 수 있습니다.
              </p>
            ) : (
              <DataTable
                rows={found.wonSuggestions.map((s) => ({
                  ...s,
                  id: s.orderNo,
                }))}
                columns={columns}
                caption="수주 확인 제안"
                offset={0}
                total={found.wonSuggestions.length}
                limit={found.wonSuggestions.length || 1}
                onPage={() => undefined}
                empty={<p className="muted">확인할 수주가 없습니다.</p>}
              />
            )}
          </section>

          <section className="section-block" aria-label="최근 활동">
            <div className="section-heading">
              <h2>최근 활동</h2>
            </div>
            {found.recent.length === 0 ? (
              <p className="muted">기록한 활동이 없습니다.</p>
            ) : (
              <ul className="timeline">
                {found.recent.map((row) => (
                  <li key={`${row.occurredAt}-${row.subject}`}>
                    <strong>{time(row.occurredAt)}</strong>{" "}
                    {ACTIVITY_LABEL[row.kind]} · {row.subject}
                    {row.target && ` — ${row.target}`}
                    {row.repName && ` (${row.repName})`}
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </div>
  );
}
