// R-02 배차 대상 — ERP 확정 출하지시를 읽어 보여 준다 (UI-02 L 패턴, DSN-23 F11·D2).
// **TMS는 여기서 아무것도 바꾸지 않는다.** 피킹 완료는 배지일 뿐 배차를 막지 않는다.
import { Link } from "react-router-dom";
import {
  Badge,
  DataTable,
  EmptyState,
  ErrorNotice,
  Loading,
  PageTitle,
  ScreenIntro,
  type Column,
} from "../shared/components";
import { moduleOff, useGet } from "./hooks";
import { MODULE_OFF, weight, type Candidate, type Candidates } from "./common";

export function picking(row: Candidate) {
  if (!row.pickingKnown) return <Badge tone="warning">모름 · WMS 꺼짐</Badge>;
  return row.pickedAt ? (
    <Badge tone="normal">피킹 완료</Badge>
  ) : (
    <Badge tone="warning">피킹 전</Badge>
  );
}

export function loadWeight(row: Candidate) {
  if (row.weightUnknown) return <Badge tone="warning">중량 모름</Badge>;
  return weight(row.weightKg);
}

const columns: Column<Candidate & { id: string }>[] = [
  { key: "id", label: "출하지시" },
  {
    key: "partnerName",
    label: "거래처",
    render: (r) => `${r.partnerName} (${r.partnerCode})`,
  },
  { key: "dueOn", label: "납기", render: (r) => r.dueOn ?? "—" },
  {
    key: "lines",
    label: "품목",
    render: (r) =>
      r.lines.map((l) => `${l.itemCode} ${l.qty}${l.unit}`).join(", "),
  },
  { key: "weightKg", label: "적재 중량", render: loadWeight },
  { key: "pickedAt", label: "피킹", render: picking },
  {
    key: "deliveryPointCode",
    label: "배송지",
    render: (r) =>
      r.deliveryPointCode ? (
        `${r.deliveryPointName} (${r.deliveryPointCode})`
      ) : (
        <Badge tone="issue">배송지 없음</Badge>
      ),
  },
  {
    key: "dispatchNo",
    label: "배차",
    render: (r) =>
      r.dispatchNo ? <Badge tone="normal">{r.dispatchNo}</Badge> : "—",
  },
];

export function CandidateList() {
  const source = useGet<Candidates>("/dispatch-candidates");
  if (moduleOff(source.error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );
  if (source.error) return <ErrorNotice error={source.error} />;
  if (!source.data) return <Loading />;
  if (source.data.sourceOff === "erp")
    return (
      <EmptyState
        reason="배차 대상은 ERP 출하지시인데 ERP를 사용하지 않도록 설정했습니다."
        action="내 공간에서 ERP 켜기"
        to="/workspace"
      />
    );
  const rows = source.data.rows.map((r) => ({ ...r, id: r.shipmentOrderNo }));
  if (!rows.length)
    return (
      <EmptyState
        reason="배차할 출하지시가 없습니다. ERP에서 출하지시를 내면 여기에 나옵니다 — 이미 출하 확정된 지시는 빠집니다."
        action="ERP 출하지시 보기"
        to="/erp/shipment-orders"
      />
    );
  return (
    <DataTable
      rows={rows}
      columns={columns}
      caption="배차 대상"
      offset={0}
      total={rows.length}
      limit={rows.length}
      onPage={() => {}}
    />
  );
}

export function Candidates() {
  return (
    <>
      <PageTitle
        id="R-02"
        title="배차 대상"
        subtitle="아직 출하 확정되지 않은 ERP 출하지시입니다"
        help="tms/r-02"
        actions={
          <Link className="button" to="/tms/dispatch-plan">
            배차 계획
          </Link>
        }
      />
      <ScreenIntro>
        <p>
          <strong>피킹 완료는 배지일 뿐 배차를 막지 않습니다.</strong> 현장은
          피킹 전에 차를 잡기도 합니다 — 다만 피킹 전 출하를 배차하면 계획
          화면이 경고합니다. <strong>적재 중량은 품목 단위 중량 × 수량</strong>
          이고, 단위 중량이 없는 품목이 한 줄이라도 있으면 "중량 모름"입니다.
        </p>
      </ScreenIntro>
      <CandidateList />
    </>
  );
}
