// PLM 배포 품목 가져오기 — MES·ERP·WMS가 같은 조각을 쓴다 (DSN-24 F41·Q1).
// **자동 동기화는 없다.** 사람이 누를 때만, 그때의 배포 리비전을 스냅샷으로 가져온다.
// 같은 리비전을 다시 눌러도 아무것도 바뀌지 않는다 — '그대로'로 센다.
import { useState } from "react";
import { Badge, DataTable, Loading, type Column } from "./components";
import { ErrorNotice } from "./components";
import { useApiLists, useApiSend } from "./hooks";

export type PlmCandidate = {
  partNo: string;
  name: string;
  unit: string;
  rev: string;
  releasedAt: string | null;
  material: string | null;
  dimensions: string | null;
  /** 이 솔루션에 이미 있는 품목 코드. 없으면 아직 안 가져온 것이다. */
  localCode: string | null;
  localRevision: string | null;
  /** 받는 쪽 규칙에 걸려 못 가져오는 이유(단위 같은 것). 없으면 null. */
  blockedReason: string | null;
  state: "NEW" | "UPDATE" | "SAME" | "BLOCKED";
};
type Result = {
  created: number;
  updated: number;
  same: number;
  blocked: number;
};

export const PLM_STATE_LABEL: Record<PlmCandidate["state"], string> = {
  NEW: "새로 들어옴",
  UPDATE: "리비전 올라감",
  SAME: "그대로",
  BLOCKED: "받을 수 없음",
};
const TONE: Record<PlmCandidate["state"], "normal" | "warning" | "issue"> = {
  NEW: "warning",
  UPDATE: "warning",
  SAME: "normal",
  BLOCKED: "issue",
};

export function PlmImport({
  base,
  note,
  onImported,
}: {
  base: string;
  note?: string;
  /** 가져온 뒤 그 화면의 목록도 다시 읽는다 — 안 그러면 넣은 품목이 위 표에 안 보인다. */
  onImported?: () => void;
}) {
  const [picked, setPicked] = useState<string[]>([]);
  const [done, setDone] = useState<Result>();
  const { data, error, reload } = useApiLists<
    [{ sourceOff: string | null; rows: PlmCandidate[] }]
  >(base, ["/plm-candidates"]);
  const { send, pending, error: saveError } = useApiSend(base, reload);

  const found = data?.[0];
  // 공통 표가 행마다 id를 요구한다. 부품 번호가 곧 그 열쇠다.
  const rows = (found?.rows ?? []).map((r) => ({ ...r, id: r.partNo }));
  const ready = rows.filter((r) => r.state === "NEW" || r.state === "UPDATE");

  async function run() {
    const answer = await send<Result>("/plm-imports", "POST", {
      partNos: picked,
    });
    if (answer) {
      setDone(answer);
      setPicked([]);
      onImported?.();
    }
  }

  const columns: Column<PlmCandidate & { id: string }>[] = [
    {
      key: "partNo",
      label: "",
      render: (r) => (
        <input
          type="checkbox"
          aria-label={`${r.partNo} 고르기`}
          checked={picked.includes(r.partNo)}
          disabled={pending || r.state === "SAME" || r.state === "BLOCKED"}
          onChange={(e) =>
            setPicked((was) =>
              e.target.checked
                ? [...was, r.partNo]
                : was.filter((no) => no !== r.partNo),
            )
          }
        />
      ),
    },
    { key: "name", label: "부품 번호", render: (r) => r.partNo },
    { key: "rev", label: "리비전" },
    { key: "unit", label: "단위" },
    { key: "material", label: "재질", render: (r) => r.material ?? "—" },
    {
      key: "localCode",
      label: "여기에는",
      render: (r) =>
        r.localCode
          ? `${r.localCode} (${r.localRevision ?? "직접 등록"})`
          : "없음",
    },
    {
      key: "state",
      label: "상태",
      render: (r) => (
        <Badge tone={TONE[r.state]}>{PLM_STATE_LABEL[r.state]}</Badge>
      ),
    },
    {
      key: "blockedReason",
      label: "메모",
      render: (r) => r.blockedReason ?? "—",
    },
  ];

  return (
    <section className="section-block" aria-label="PLM에서 가져오기">
      <div className="section-heading">
        <h2>PLM에서 가져오기</h2>
        <div className="actions">
          <button
            type="button"
            className="secondary"
            disabled={pending || !ready.length}
            onClick={() => setPicked(ready.map((r) => r.partNo))}
          >
            가져올 것 모두 고르기
          </button>
          <button
            type="button"
            disabled={pending || !picked.length}
            onClick={() => void run()}
          >
            {picked.length}건 가져오기
          </button>
        </div>
      </div>
      <p className="muted">
        설계가 <strong>배포한 리비전만</strong> 나옵니다. 가져오기는 그때의{" "}
        <strong>스냅샷</strong>이라 자동으로 따라가지 않습니다 — 설계가 새
        리비전을 배포하면 다시 눌러야 반영됩니다. 이미 있는 품목은 PLM이 주는
        칸만 고치고 나머지는 그대로 둡니다. {note}
      </p>
      <ErrorNotice error={saveError} />
      <ErrorNotice error={error} retry={reload} />
      {done && (
        <p className="muted" role="status">
          새로 {done.created}건 · 갱신 {done.updated}건 · 그대로 {done.same}건
          {done.blocked ? ` · 받을 수 없음 ${done.blocked}건` : ""}
        </p>
      )}
      {!data ? (
        !error && <Loading />
      ) : found?.sourceOff ? (
        <p className="muted">
          PLM을 사용하지 않습니다. 내 공간에서 켤 수 있습니다.
        </p>
      ) : (
        <DataTable
          rows={rows}
          columns={columns}
          caption="PLM 배포 품목"
          offset={0}
          total={rows.length}
          limit={rows.length || 1}
          onPage={() => undefined}
          empty={<p className="muted">설계가 배포한 품목이 없습니다.</p>}
        />
      )}
    </section>
  );
}
