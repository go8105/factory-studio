// M-23 POP 가져오기 — 현장 단말이 확정한 입력을 MES 규칙으로 다시 검증해 반영한다 (DSN-22 Q1).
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
  ARRIVE: "공정 입고",
  START: "작업 시작",
  COMPLETE: "작업 완료",
  ISSUE: "자재 투입",
  PACK: "패킹",
  RECEIVE: "완제품 입고",
  DOWNTIME: "비가동",
  INSPECT: "공정 검사",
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
        id="M-23"
        title="POP 가져오기"
        help="mes/m-23"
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
        POP는 현장 입력을 자기 원장에 쌓기만 합니다. 실적·입고가 되는 것은
        여기서입니다 — MES가 경로 순서·BOM·입수 같은 자기 규칙으로 다시
        검증하고, 맞지 않으면 사유와 함께 거부합니다. POP 기록은 바꾸지
        않습니다.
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
