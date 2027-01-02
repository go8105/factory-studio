// "<솔루션>에서 가져오기" — ERP 거래처·견적 초안(DSN-25 Q1·Q2)과 판매계획 초안(DSN-26 Q3),
// WMS 안전재고(DSN-26 Q5)가 같은 조각을 쓴다.
// **주는 쪽은 남의 스키마에 쓰지 않는다.** 받는 쪽이 사람이 누를 때 직접 복사해 넣는다.
// 자동 동기화는 없다 — 사람이 누를 때만, 그때의 값을 스냅샷으로 가져온다.
// 같은 것을 다시 눌러도 늘지 않는다('그대로'로 센다).
import { useState, type ReactNode } from "react";
import {
  Badge,
  DataTable,
  ErrorNotice,
  Loading,
  type Column,
} from "./components";
import { useApiLists, useApiSend } from "./hooks";

export type ImportCandidate = {
  /** 주는 쪽 열쇠(고객사 코드·견적 요청 번호·대상 월·품목 코드). */
  ref: string;
  name: string;
  caption: string;
  detail: string;
  /** 여기에 이미 만들어 둔 것. 없으면 아직 안 가져온 것이다. */
  localCode: string | null;
  /** 가져오기는 되지만 알아 둘 것(형식이 달라 비우는 칸 같은 것). */
  note: string | null;
  /** 받는 쪽 규칙에 걸려 못 가져오는 이유. 없으면 null. */
  blockedReason: string | null;
  state: "NEW" | "SAME" | "BLOCKED";
};
type Result = { created: number; same: number; blocked: number };

export const IMPORT_STATE_LABEL: Record<ImportCandidate["state"], string> = {
  NEW: "가져올 수 있음",
  SAME: "그대로",
  BLOCKED: "받을 수 없음",
};
const TONE: Record<ImportCandidate["state"], "normal" | "warning" | "issue"> = {
  NEW: "warning",
  SAME: "normal",
  BLOCKED: "issue",
};

export function SourceImport({
  source,
  base,
  path,
  importPath,
  field,
  title,
  labels,
  note,
  onImported,
}: {
  /** 주는 솔루션 이름. 꺼져 있다고 말할 때 쓴다. */
  source: string;
  base: string;
  path: string;
  importPath: string;
  /** 보내는 본문의 칸 이름(`codes` · `requestNos` · `months`). */
  field: string;
  title: string;
  labels: { ref: string; name: string; caption: string; detail: string };
  note: ReactNode;
  /** 가져온 뒤 그 화면의 목록도 다시 읽는다 — 안 그러면 넣은 것이 위 표에 안 보인다. */
  onImported?: () => void;
}) {
  const [picked, setPicked] = useState<string[]>([]);
  const [done, setDone] = useState<Result>();
  const { data, error, reload } = useApiLists<
    [{ sourceOff: string | null; rows: ImportCandidate[] }]
  >(base, [path]);
  const { send, pending, error: saveError } = useApiSend(base, reload);

  const found = data?.[0];
  // 공통 표가 행마다 id를 요구한다. 주는 쪽 번호가 곧 그 열쇠다.
  const rows = (found?.rows ?? []).map((r) => ({ ...r, id: r.ref }));
  const ready = rows.filter((r) => r.state === "NEW");

  async function run() {
    const answer = await send<Result>(importPath, "POST", { [field]: picked });
    if (answer) {
      setDone(answer);
      setPicked([]);
      onImported?.();
    }
  }

  const columns: Column<ImportCandidate & { id: string }>[] = [
    {
      key: "ref",
      label: "",
      render: (r) => (
        <input
          type="checkbox"
          aria-label={`${r.ref} 고르기`}
          checked={picked.includes(r.ref)}
          disabled={pending || r.state !== "NEW"}
          onChange={(e) =>
            setPicked((was) =>
              e.target.checked
                ? [...was, r.ref]
                : was.filter((ref) => ref !== r.ref),
            )
          }
        />
      ),
    },
    { key: "id", label: labels.ref, render: (r) => r.ref },
    { key: "name", label: labels.name },
    { key: "caption", label: labels.caption },
    { key: "detail", label: labels.detail },
    {
      key: "localCode",
      label: "여기에는",
      render: (r) => r.localCode ?? "없음",
    },
    {
      key: "state",
      label: "상태",
      render: (r) => (
        <Badge tone={TONE[r.state]}>{IMPORT_STATE_LABEL[r.state]}</Badge>
      ),
    },
    {
      key: "blockedReason",
      label: "메모",
      wrap: true,
      render: (r) => r.blockedReason ?? r.note ?? "—",
    },
  ];

  return (
    <section className="section-block" aria-label={title}>
      <div className="section-heading">
        <h2>{title}</h2>
        <div className="actions">
          <button
            type="button"
            className="secondary"
            disabled={pending || !ready.length}
            onClick={() => setPicked(ready.map((r) => r.ref))}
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
      <p className="muted">{note}</p>
      <ErrorNotice error={saveError} />
      <ErrorNotice error={error} retry={reload} />
      {done && (
        <p className="muted" role="status">
          새로 {done.created}건 · 그대로 {done.same}건
          {done.blocked ? ` · 받을 수 없음 ${done.blocked}건` : ""}
        </p>
      )}
      {!data ? (
        !error && <Loading />
      ) : found?.sourceOff ? (
        <p className="muted">
          {source}을(를) 사용하지 않습니다. 내 공간에서 켤 수 있습니다.
        </p>
      ) : (
        <DataTable
          rows={rows}
          columns={columns}
          caption={title}
          offset={0}
          total={rows.length}
          limit={rows.length || 1}
          onPage={() => undefined}
          empty={<p className="muted">가져올 것이 없습니다.</p>}
        />
      )}
    </section>
  );
}
