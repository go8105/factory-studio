// M-15 PLM E-BOM 가져오기 (DSN-24 F41·Q4).
// **가져온 BOM은 작성 중으로 들어온다.** PLM은 공정 투입을 모른다 — 어느 공정에서 무엇을
// 내리는지와 손실률은 생산이 채우고 그다음 게시한다. 바로 게시하면 공정이 빈 BOM이
// 작업지시에 걸린다.
import { useState } from "react";
import {
  Badge,
  DataTable,
  ErrorNotice,
  Loading,
  type Column,
} from "../shared/components";
import { useLists, useSend } from "./common";

type BomCandidate = {
  partNo: string;
  name: string;
  rev: string;
  releasedAt: string | null;
  lineCount: number;
  /** 이미 가져왔으면 `BOM코드:버전`. */
  localCode: string | null;
  /** MES 품목으로 아직 없는 부품들. 비어 있어야 가져올 수 있다. */
  missingItems: string[];
  state: "NEW" | "SAME";
};

export function PlmBomImport({ onImported }: { onImported?: () => void }) {
  const [done, setDone] = useState<string>();
  const { data, error, reload } = useLists<
    [{ sourceOff: string | null; rows: BomCandidate[] }]
  >(["/plm-bom-candidates"]);
  const { send, pending, error: saveError } = useSend(reload);

  const found = data?.[0];
  // 공통 표가 행마다 id를 요구한다. 부품 번호가 곧 그 열쇠다.
  const rows = (found?.rows ?? []).map((r) => ({ ...r, id: r.partNo }));

  async function run(partNo: string) {
    const answer = await send<{ bom: string; created: boolean }>(
      "/plm-bom-imports",
      "POST",
      { partNo },
    );
    if (!answer) return;
    onImported?.();
    setDone(
      answer.created
        ? `${answer.bom}을(를) 작성 중으로 만들었습니다.`
        : `${answer.bom}으로 이미 가져온 리비전입니다.`,
    );
  }

  const columns: Column<BomCandidate & { id: string }>[] = [
    { key: "partNo", label: "부품 번호" },
    { key: "name", label: "품명" },
    { key: "rev", label: "리비전" },
    { key: "lineCount", label: "구성" },
    {
      key: "localCode",
      label: "여기에는",
      render: (r) => r.localCode ?? "없음",
    },
    {
      key: "missingItems",
      label: "먼저 가져올 품목",
      render: (r) => (r.missingItems.length ? r.missingItems.join(", ") : "—"),
    },
    {
      key: "state",
      label: "",
      render: (r) =>
        r.state === "SAME" ? (
          <Badge tone="normal">그대로</Badge>
        ) : (
          <button
            type="button"
            className="link-button"
            disabled={pending || r.missingItems.length > 0}
            onClick={() => void run(r.partNo)}
          >
            가져오기
          </button>
        ),
    },
  ];

  return (
    <section className="section-block" aria-label="PLM에서 BOM 가져오기">
      <div className="section-heading">
        <h2>PLM에서 BOM 가져오기</h2>
      </div>
      <p className="muted">
        설계가 배포한 E-BOM을 <strong>작성 중 제조 BOM</strong>으로 베껴 옵니다.
        공정 투입과 손실률은 PLM이 모릅니다 — 채운 뒤에 게시하세요. 상위·하위
        품목이 <strong>M-12에 먼저 있어야</strong> 만들 수 있습니다.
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
          caption="PLM 배포 E-BOM"
          offset={0}
          total={rows.length}
          limit={rows.length || 1}
          onPage={() => undefined}
          empty={<p className="muted">배포한 E-BOM이 없습니다.</p>}
        />
      )}
    </section>
  );
}
