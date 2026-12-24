// W-16 POP 가져오기 — 현장 단말이 확정한 입력을 WMS 규칙으로 다시 검증해 반영한다 (DSN-22 Q1).
// 이 화면의 본문은 성공이 아니라 **거부 사유**다. 현장은 왜 안 들어갔는지를 묻는다.
import {
  Badge,
  type Column,
  DataTable,
  ErrorNotice,
  Loading,
  PageTitle,
} from "../shared/components";
import { ModuleOff, moduleOff, useLists, useSend } from "./common";

type PopImport = {
  id: number;
  popEntryRef: string;
  entryKind: string;
  barcodeValue: string;
  importedAt: string;
  result: "APPLIED" | "REJECTED";
  rejectReason: string | null;
};

const KIND: Record<string, string> = {
  RECEIVE: "입고 검수",
  PUTAWAY: "적치",
  PICK: "피킹",
  ISSUE: "생산 불출",
  COUNT: "실사",
  MOVE: "위치 이동",
  CANCEL: "취소",
};

export function PopImports() {
  const { data, error, reload } = useLists<[PopImport[]]>(["/pop-imports"]);
  const { send, pending, error: saveError } = useSend(reload);
  if (moduleOff(error)) return <ModuleOff />;
  const rows = data?.[0] ?? [];

  const columns: Column<PopImport>[] = [
    { key: "popEntryRef", label: "입력 번호" },
    {
      key: "entryKind",
      label: "종류",
      render: (r) => KIND[r.entryKind] ?? r.entryKind,
    },
    { key: "barcodeValue", label: "바코드" },
    {
      key: "importedAt",
      label: "가져온 때",
      render: (r) => new Date(r.importedAt).toLocaleString("ko-KR"),
    },
    {
      key: "result",
      label: "결과",
      render: (r) => (
        <Badge tone={r.result === "APPLIED" ? "normal" : "issue"}>
          {r.result === "APPLIED" ? "반영됨" : "거부"}
        </Badge>
      ),
    },
    {
      key: "rejectReason",
      label: "거부 사유",
      render: (r) => r.rejectReason ?? "-",
    },
  ];

  return (
    <div className="page">
      <PageTitle
        id="W-16"
        title="POP 가져오기"
        help="wms/w-16"
        actions={
          <button
            type="button"
            disabled={pending}
            onClick={() => void send("/pop-imports", "POST", {})}
          >
            지금 가져오기
          </button>
        }
      />
      <ErrorNotice error={error} retry={reload} />
      <ErrorNotice error={saveError} />
      <p className="notice">
        POP는 현장 입력을 자기 원장에 쌓기만 합니다. 재고가 움직이는 것은
        여기서입니다 — WMS가 지시 수량·위치 유형·실사 잠금·마감 같은 자기
        규칙으로 다시 검증하고, 맞지 않으면 사유와 함께 거부합니다. 검수·피킹·
        불출은 지시의 줄이 다 차야 확정되므로, 그 전에는 줄만 채워집니다.
      </p>
      {!data ? (
        <Loading />
      ) : (
        <DataTable
          rows={rows}
          columns={columns}
          caption="POP 가져오기 결과"
          offset={0}
          total={rows.length}
          limit={rows.length || 1}
          onPage={() => undefined}
          empty="아직 가져온 입력이 없습니다."
        />
      )}
    </div>
  );
}
