// ERP 거래처 코드 잇기 — CR-03 안에서 쓴다 (DSN-25 Q1).
// **자동 동기화는 없다.** ERP가 "CRM에서 가져오기"로 거래처를 만든 뒤, 사람이 여기서 잇는다.
// 이을 것이 없으면 이 조각은 아무것도 그리지 않는다.
import { ErrorNotice } from "../shared/components";
import { useLists, useSend } from "./common";

type Link = {
  code: string;
  name: string;
  partnerCode: string;
  partnerName: string;
};

export function PartnerLinks({ onLinked }: { onLinked: () => void }) {
  const { data, error, reload } = useLists<
    [{ sourceOff: string | null; rows: Link[] }]
  >(["/partner-links"]);
  const { send, pending, error: saveError } = useSend(reload);
  const found = data?.[0];

  // ERP가 꺼졌거나 이을 것이 없으면 조용히 비운다 — 늘 뜨는 안내는 읽히지 않는다.
  if (found?.sourceOff || !found?.rows?.length) return null;

  return (
    <section className="section-block" aria-label="ERP 거래처 잇기">
      <div className="section-heading">
        <h2>ERP 거래처 잇기 {found.rows.length}</h2>
        <div className="actions">
          <button
            type="button"
            disabled={pending}
            onClick={() =>
              void send("/partner-links", "POST").then(
                (done) => done && onLinked(),
              )
            }
          >
            {found.rows.length}곳 잇기
          </button>
        </div>
      </div>
      <p className="muted">
        ERP가 <strong>"CRM에서 가져오기"</strong>로 거래처를 만들었습니다.
        코드는 <strong>자동으로 따라오지 않습니다</strong> — 여기서 이어야 고객
        360이 ERP 거래를 읽습니다.
      </p>
      <ErrorNotice error={saveError} />
      <ErrorNotice error={error} retry={reload} />
      <ul>
        {found.rows.map((row) => (
          <li key={row.code}>
            {row.code} {row.name} → 거래처 <strong>{row.partnerCode}</strong>{" "}
            {row.partnerName}
          </li>
        ))}
      </ul>
    </section>
  );
}
