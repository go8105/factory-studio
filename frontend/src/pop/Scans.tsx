// T-21 스캔 원장 조회 (DSN-22 F41). **본문은 거부다** — 현장이 왜 못 했는지를 여기서 센다.
// MES·WMS가 "스캔 원장은 POP"로 넘긴 그 원장이다.
import { useState } from "react";
import {
  Badge,
  type Column,
  DataTable,
  ErrorNotice,
  Loading,
  PageTitle,
} from "../shared/components";
import {
  MODE_LABEL,
  ModuleOff,
  moduleOff,
  type ScanRow,
  type Terminal,
  useLists,
} from "./common";

const KIND: Record<string, string> = {
  LOT: "LOT",
  BOX: "박스",
  PALLET: "팔레트",
  WORK_ORDER: "작업지시",
  WORKER: "작업자",
  EQUIPMENT: "설비",
  LOCATION: "위치",
  MATERIAL_LOT: "자재 LOT",
  ITEM: "품목",
  UNKNOWN: "모름",
};
const TONE = { OK: "normal", WARN: "warning", REJECT: "issue" } as const;
const RESULT = { OK: "정상", WARN: "경고", REJECT: "거부" } as const;

export function Scans() {
  const [terminal, setTerminal] = useState("");
  const [result, setResult] = useState("");
  const { data, error, reload } = useLists<[Terminal[]]>([
    "/terminals?limit=200",
  ]);
  const terminals = data?.[0] ?? [];
  // shortcut: 최근 200건만 센다. 보존이 90일이라 한 화면에 담긴다 — 넘치면 기간 필터를 붙인다.
  const live = useLists<[ScanRow[]]>([
    `/scans?limit=200${terminal ? `&terminal=${terminal}` : ""}${
      result ? `&result=${result}` : ""
    }`,
  ]);
  const rows = live.data?.[0] ?? [];
  if (moduleOff(error)) return <ModuleOff />;

  const columns: Column<ScanRow>[] = [
    {
      key: "scannedAt",
      label: "찍은 때",
      render: (r) => new Date(r.scannedAt).toLocaleString("ko-KR"),
    },
    {
      key: "terminalCode",
      label: "단말",
      render: (r) => `${r.terminalName} (${MODE_LABEL[r.terminalMode]})`,
    },
    { key: "operatorName", label: "작업자" },
    { key: "barcodeValue", label: "바코드" },
    {
      key: "targetKind",
      label: "대상",
      render: (r) => KIND[r.targetKind] ?? r.targetKind,
    },
    {
      key: "result",
      label: "결과",
      render: (r) => <Badge tone={TONE[r.result]}>{RESULT[r.result]}</Badge>,
    },
    { key: "message", label: "안내", render: (r) => r.message ?? "-" },
  ];

  return (
    <div className="page">
      <PageTitle
        id="T-21"
        title="스캔 원장"
        help="pop/t-21"
        actions={
          <>
            <label>
              단말
              <select
                value={terminal}
                onChange={(e) => setTerminal(e.target.value)}
              >
                <option value="">전체</option>
                {terminals.map((t) => (
                  <option key={t.code} value={t.code}>
                    {t.code} {t.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              결과
              <select
                value={result}
                onChange={(e) => setResult(e.target.value)}
              >
                <option value="">전체</option>
                <option value="OK">정상</option>
                <option value="WARN">경고</option>
                <option value="REJECT">거부</option>
              </select>
            </label>
          </>
        }
      />
      <ErrorNotice error={error} retry={reload} />
      <ErrorNotice error={live.error} retry={live.reload} />
      <p className="notice">
        스캔은 결과가 무엇이든 남습니다. 거부된 스캔이 쌓이는 자리와 시간대가
        현장의 문제를 그대로 가리킵니다. 보존은 90일입니다.
      </p>
      {!live.data ? (
        <Loading />
      ) : (
        <DataTable
          rows={rows}
          columns={columns}
          caption="스캔 원장"
          offset={0}
          total={rows.length}
          limit={rows.length || 1}
          onPage={() => undefined}
          empty="아직 찍은 기록이 없습니다."
        />
      )}
    </div>
  );
}
