// PD-11 가져가기 현황 — 어느 솔루션이 어느 리비전까지 반영했는가 (DSN-24 F42).
// **PLM은 누가 가져갔는지 적어 두지 않는다.** 볼 때마다 각 솔루션에게 되물어 만든다(Q1).
// 그래서 꺼진 솔루션은 '안 가져감'이 아니라 **'모름'** 이다 — 둘을 같은 칸에 그리면 거짓말이다.
import {
  Badge,
  DataTable,
  EmptyState,
  ErrorNotice,
  Loading,
  PageTitle,
  type Column,
} from "../shared/components";
import {
  MODULE_OFF,
  moduleOff,
  useLists,
  type Takeaway,
  type TakeawayEco,
  type TakeawayMark,
  type TakeawayPart,
} from "./common";

const LABEL: Record<string, string> = {
  mes: "MES",
  erp: "ERP",
  wms: "WMS",
  qms: "QMS",
};

/** 가져간 자리 하나. 꺼진 솔루션은 '모름', 안 가져갔으면 '—'. */
function Mark({ mark, off }: { mark: TakeawayMark | null; off: boolean }) {
  if (off) return <span className="muted">모름</span>;
  if (!mark) return <>—</>;
  return (
    <Badge tone={mark.current ? "normal" : "warning"}>
      {mark.revision ?? "직접 등록"}
      {mark.current ? "" : " 옛 리비전"}
    </Badge>
  );
}

export function TakeawayScreen() {
  const { data, error, reload } = useLists<[Takeaway]>(["/takeaway"]);
  const found = data?.[0];

  if (moduleOff(error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );

  const off = found?.sourceOff ?? [];
  const partColumns: Column<TakeawayPart & { id: string }>[] = [
    { key: "partNo", label: "부품 번호" },
    { key: "name", label: "품명" },
    { key: "rev", label: "배포 리비전" },
    {
      key: "mes",
      label: "MES 품목",
      render: (r) => <Mark mark={r.mes} off={off.includes("mes")} />,
    },
    {
      key: "bom",
      label: "MES BOM",
      render: (r) => <Mark mark={r.bom} off={off.includes("mes")} />,
    },
    {
      key: "erp",
      label: "ERP 품목",
      render: (r) => <Mark mark={r.erp} off={off.includes("erp")} />,
    },
    {
      key: "wms",
      label: "WMS 품목",
      render: (r) => <Mark mark={r.wms} off={off.includes("wms")} />,
    },
  ];
  const ecoColumns: Column<TakeawayEco & { id: string }>[] = [
    { key: "ecoNo", label: "지시 번호" },
    { key: "title", label: "제목" },
    { key: "partCount", label: "대상 품목" },
    {
      key: "noticeCodes",
      label: "QMS 4M 신고",
      render: (r) =>
        off.includes("qms") ? (
          <span className="muted">모름</span>
        ) : r.noticeCodes.length ? (
          r.noticeCodes.join(", ")
        ) : (
          "—"
        ),
    },
  ];

  return (
    <div className="page">
      <PageTitle
        id="PD-11"
        title="가져가기 현황"
        subtitle="배포한 리비전을 어느 솔루션이 어디까지 반영했는지 봅니다"
        help="plm/pd-11"
      />
      <p className="muted">
        PLM은 <strong>누가 가져갔는지 적어 두지 않습니다.</strong> 볼 때마다 각
        솔루션에게 되물어 만듭니다. 그래서 끈 솔루션은 '안 가져감'이 아니라{" "}
        <strong>'모름'</strong>입니다. 가져오기는 각 솔루션의 품목 화면에서
        누릅니다 — PLM이 밀어 넣지 않습니다.
      </p>
      <ErrorNotice error={error} retry={reload} />
      {!found ? (
        !error && <Loading />
      ) : (
        <>
          {off.length > 0 && (
            <p className="muted">
              사용하지 않는 솔루션: {off.map((k) => LABEL[k] ?? k).join(", ")}
            </p>
          )}
          <section className="section-block" aria-label="배포 품목">
            <div className="section-heading">
              <h2>배포 품목 {found.parts.length}</h2>
            </div>
            <DataTable
              rows={found.parts.map((r) => ({ ...r, id: r.partNo }))}
              columns={partColumns}
              caption="배포 품목 가져가기 현황"
              offset={0}
              total={found.parts.length}
              limit={found.parts.length || 1}
              onPage={() => undefined}
              empty={
                <p className="muted">
                  배포한 품목이 없습니다. 설계 변경 지시로 배포하세요.
                </p>
              }
            />
          </section>
          <section className="section-block" aria-label="배포 설계 변경">
            <div className="section-heading">
              <h2>배포 설계 변경 {found.ecos.length}</h2>
            </div>
            <DataTable
              rows={found.ecos.map((r) => ({ ...r, id: r.ecoNo }))}
              columns={ecoColumns}
              caption="배포 설계 변경 가져가기 현황"
              offset={0}
              total={found.ecos.length}
              limit={found.ecos.length || 1}
              onPage={() => undefined}
              empty={<p className="muted">배포한 설계 변경이 없습니다.</p>}
            />
          </section>
        </>
      )}
    </div>
  );
}
