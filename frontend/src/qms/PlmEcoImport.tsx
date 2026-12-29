// Q-12 PLM 설계 변경 가져오기 (DSN-24 F25·Q3).
// **QMS가 PLM에서 받는 것은 품목이 아니라 설계 변경이다.** 배포한 ECO가 4M 신고 후보가 되고,
// 고른 것만 신고로 들어온다. ECO 하나에 품목이 여럿이면 **품목마다 신고 한 건**이다 —
// 4M은 품목 단위로 초품 검사를 걸기 때문이다.
// **4M 구분은 사람이 고른다.** PLM은 그 변경이 자재인지 방법인지 모른다.
import { useState } from "react";
import {
  Badge,
  DataTable,
  ErrorNotice,
  Loading,
  type Column,
} from "../shared/components";
import { CHANGE_TYPE, useLists, useSend, type ChangeType } from "./common";

type EcoCandidate = {
  ecoNo: string;
  title: string;
  description: string;
  effectiveOn: string | null;
  releasedAt: string | null;
  parts: { partNo: string; rev: string; changeNote: string | null }[];
  localCodes: string[];
  blockedReason: string | null;
  state: "NEW" | "SAME" | "BLOCKED";
};

export function PlmEcoImport({ onImported }: { onImported?: () => void }) {
  const [kind, setKind] = useState<ChangeType>("MATERIAL");
  const [done, setDone] = useState<string>();
  const { data, error, reload } = useLists<
    [{ sourceOff: string | null; rows: EcoCandidate[] }]
  >(["/plm-candidates"]);
  const { send, pending, error: saveError } = useSend(reload);

  const found = data?.[0];
  // 공통 표가 행마다 id를 요구한다. 지시 번호가 곧 그 열쇠다.
  const rows = (found?.rows ?? []).map((r) => ({ ...r, id: r.ecoNo }));

  async function run(ecoNo: string) {
    const answer = await send<{ created: string[]; same: number }>(
      "/plm-imports",
      "POST",
      { ecoNo, changeType: kind },
    );
    if (!answer) return;
    onImported?.();
    setDone(
      answer.created.length
        ? `신고 ${answer.created.length}건을 만들었습니다: ${answer.created.join(", ")}`
        : "이미 신고한 지시입니다.",
    );
  }

  const columns: Column<EcoCandidate & { id: string }>[] = [
    { key: "ecoNo", label: "지시 번호" },
    { key: "title", label: "제목" },
    {
      key: "effectiveOn",
      label: "적용일",
      render: (r) => r.effectiveOn ?? "—",
    },
    {
      key: "parts",
      label: "대상 품목",
      render: (r) =>
        r.parts.length
          ? r.parts.map((p) => `${p.partNo} ${p.rev}`).join(", ")
          : "없음",
    },
    {
      key: "localCodes",
      label: "신고",
      render: (r) => (r.localCodes.length ? r.localCodes.join(", ") : "—"),
    },
    {
      key: "state",
      label: "",
      render: (r) =>
        r.state === "SAME" ? (
          <Badge tone="normal">그대로</Badge>
        ) : r.state === "BLOCKED" ? (
          <span className="muted">{r.blockedReason}</span>
        ) : (
          <button
            type="button"
            className="link-button"
            disabled={pending}
            onClick={() => void run(r.ecoNo)}
          >
            4M 신고 만들기
          </button>
        ),
    },
  ];

  return (
    <section className="section-block" aria-label="PLM에서 가져오기">
      <div className="section-heading">
        <h2>PLM 설계 변경에서 가져오기</h2>
        <div className="field">
          <label htmlFor="plm-change-type">4M 구분</label>
          <select
            id="plm-change-type"
            value={kind}
            onChange={(e) => setKind(e.target.value as ChangeType)}
          >
            {Object.entries(CHANGE_TYPE).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </div>
      </div>
      <p className="muted">
        설계가 <strong>배포한 지시</strong>만 후보입니다. 대상 품목마다 신고 한
        건이 생기고, 모두 <strong>신청 중</strong>으로 들어옵니다 — 승인과 초품
        검사는 그대로 이 화면에서 합니다. 반려한 신고는 다시 후보로 돌아옵니다.
      </p>
      <ErrorNotice error={saveError} />
      <ErrorNotice error={error} retry={reload} />
      {done && (
        <p className="muted" role="status">
          {done}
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
          caption="PLM 배포 설계 변경"
          offset={0}
          total={rows.length}
          limit={rows.length || 1}
          onPage={() => undefined}
          empty={<p className="muted">배포한 설계 변경이 없습니다.</p>}
        />
      )}
    </section>
  );
}
