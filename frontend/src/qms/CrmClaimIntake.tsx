// CRM 품질 문의 접수 — Q-09 안에서 쓴다 (DSN-14 Q4 · DSN-25 F32).
// **클레임은 QMS가 소유한다.** CRM은 품질 문의를 넘겨 놓을 뿐이고, 조사·회신·종결은 여기서 한다.
// **한 건씩 받는다.** 클레임에는 수량과 심각도가 있어야 하는데 문의에는 그 둘이 없다 —
// 지어내지 않고 받는 사람이 적는다.
import { useState } from "react";
import { Badge, ErrorNotice, Loading } from "../shared/components";
import { useApiLists, useApiSend } from "../shared/hooks";

const QMS = "/api/v1/qms";
type Candidate = {
  ref: string;
  name: string;
  caption: string;
  detail: string;
  content: string;
  localCode: string | null;
  blockedReason: string | null;
  state: "NEW" | "SAME" | "BLOCKED";
};
const SEVERITY: [string, string][] = [
  ["MINOR", "경미"],
  ["MAJOR", "중대"],
  ["CRITICAL", "치명"],
];

export function CrmClaimIntake({ onReceived }: { onReceived: () => void }) {
  const [draft, setDraft] = useState<
    Record<string, { qty: string; severity: string }>
  >({});
  const [done, setDone] = useState<string>();
  const { data, error, reload } = useApiLists<
    [{ sourceOff: string | null; rows: Candidate[] }]
  >(QMS, ["/crm-inquiries"]);
  const { send, pending, error: saveError } = useApiSend(QMS, reload);
  const found = data?.[0];

  // CRM이 꺼졌거나 넘어온 문의가 없으면 조용히 비운다.
  if (!found || found.sourceOff || found.rows.length === 0) return null;

  const of = (ref: string) => draft[ref] ?? { qty: "", severity: "MAJOR" };

  return (
    <section className="section-block" aria-label="CRM 품질 문의 접수">
      <div className="section-heading">
        <h2>CRM 품질 문의 {found.rows.length}</h2>
      </div>
      <p className="muted">
        영업이 넘긴 품질 문의입니다. 받으면{" "}
        <strong>클레임이 되고 QMS가 소유</strong>
        합니다 — CRM은 진행을 읽기만 합니다.{" "}
        <strong>수량과 심각도는 문의에 없으니 적어 주세요.</strong>
      </p>
      <ErrorNotice error={saveError} />
      <ErrorNotice error={error} retry={reload} />
      {done && (
        <p className="muted" role="status">
          {done}
        </p>
      )}
      {!data ? (
        <Loading />
      ) : (
        <ul className="intake-list">
          {found.rows.map((row) => (
            <li key={row.ref}>
              <p>
                <strong>{row.ref}</strong> {row.name} · {row.caption} ·{" "}
                {row.detail}{" "}
                {row.state === "SAME" && (
                  <Badge tone="normal">접수함 {row.localCode}</Badge>
                )}
                {row.state === "BLOCKED" && (
                  <Badge tone="issue">받을 수 없음</Badge>
                )}
              </p>
              <p className="muted">{row.content}</p>
              {row.blockedReason && (
                <p className="muted">{row.blockedReason}</p>
              )}
              {row.state === "NEW" && (
                <form
                  className="inline-form"
                  onSubmit={(event) => {
                    event.preventDefault();
                    const values = of(row.ref);
                    if (pending || !values.qty.trim()) return;
                    void send<{ claimNo: string }>("/crm-claims", "POST", {
                      inquiryNo: row.ref,
                      qty: values.qty.trim(),
                      severity: values.severity,
                    }).then((made) => {
                      if (made) {
                        setDone(`${row.ref} → 클레임 ${made.claimNo}`);
                        onReceived();
                      }
                    });
                  }}
                >
                  <label>
                    불량 수량
                    <input
                      value={of(row.ref).qty}
                      inputMode="decimal"
                      required
                      onChange={(e) =>
                        setDraft({
                          ...draft,
                          [row.ref]: { ...of(row.ref), qty: e.target.value },
                        })
                      }
                    />
                  </label>
                  <label>
                    심각도
                    <select
                      value={of(row.ref).severity}
                      onChange={(e) =>
                        setDraft({
                          ...draft,
                          [row.ref]: {
                            ...of(row.ref),
                            severity: e.target.value,
                          },
                        })
                      }
                    >
                      {SEVERITY.map(([value, label]) => (
                        <option key={value} value={value}>
                          {label}
                        </option>
                      ))}
                    </select>
                  </label>
                  <button
                    type="submit"
                    disabled={pending || !of(row.ref).qty.trim()}
                  >
                    클레임으로 접수
                  </button>
                </form>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
