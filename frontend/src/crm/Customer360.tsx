// 고객 360 — 한 고객사를 ERP·QMS·TMS까지 한 장에 (DSN-25 F04·F51). CR-03 안에서 쓴다.
// **꺼진 솔루션은 0이 아니라 '모름'이다.** 거래가 없는 것과 ERP를 안 쓰는 것은 다르고,
// 등급도 마찬가지다 — 매출이 없으면 C가 아니라 '등급 없음'이다.
import { Badge, ErrorNotice, Loading } from "../shared/components";
import { useLists, won } from "./common";

type Trade = {
  orderCount: number;
  lastOrderedOn: string | null;
  salesCount: number;
  salesAmount: string;
  receivableOpen: string;
};
type Claim = {
  claimNo: string;
  itemCode: string;
  lotNo: string | null;
  severity: string;
  status: string;
  receivedOn: string;
};
type Delivery = {
  shipmentOrderNo: string;
  status: string;
  receiverName: string | null;
  finishedAt: string | null;
};
type View = {
  accountId: number;
  code: string;
  name: string;
  erpPartnerCode: string | null;
  erpOff: boolean;
  /** 거래처가 없거나 거래가 없으면 null — 0원과 구분한다. */
  trade: Trade | null;
  yearSales: string | null;
  grade: "A" | "B" | "C" | null;
  qmsOff: boolean;
  claims: Claim[];
  tmsOff: boolean;
  deliveries: Delivery[];
};
const SEVERITY: Record<string, string> = {
  MINOR: "경미",
  MAJOR: "중대",
  CRITICAL: "치명",
};

export function Customer360({ accountId }: { accountId: number }) {
  const { data, error, reload } = useLists<[View]>([
    `/accounts/${accountId}/360`,
  ]);
  const found = data?.[0];

  return (
    <section className="section-block" aria-label="고객 360">
      <div className="section-heading">
        <h3>고객 360</h3>
      </div>
      <p className="muted">
        ERP 거래·QMS 클레임·TMS 배송을 <strong>읽기만</strong> 합니다. 솔루션을
        쓰지 않으면 0이 아니라 <strong>모른다</strong>고 적습니다.
      </p>
      <ErrorNotice error={error} retry={reload} />
      {!found ? (
        !error && <Loading />
      ) : !found.erpPartnerCode ? (
        <p className="muted">
          ERP 거래처가 아직 없습니다. 거래가 시작되면 ERP에서{" "}
          <strong>"CRM에서 가져오기"</strong>로 거래처를 만들고 위에서 코드를
          잇습니다.
        </p>
      ) : (
        <>
          <p className="muted">
            ERP 거래처 <strong>{found.erpPartnerCode}</strong> · 등급{" "}
            <strong>
              {found.grade ?? "없음 (최근 12개월 매출이 없습니다)"}
            </strong>
            {found.yearSales && ` · 최근 12개월 ${won(found.yearSales)}`}
          </p>

          <h4>ERP 거래</h4>
          {found.erpOff ? (
            <p className="muted">ERP를 사용하지 않아 모릅니다.</p>
          ) : !found.trade ? (
            <p className="muted">거래가 없습니다.</p>
          ) : (
            <ul>
              <li>
                수주 <strong>{found.trade.orderCount}건</strong>
                {found.trade.lastOrderedOn &&
                  ` · 마지막 ${found.trade.lastOrderedOn}`}
              </li>
              <li>
                매출 <strong>{won(found.trade.salesAmount)}</strong> (
                {found.trade.salesCount}건)
              </li>
              <li>
                채권 잔액 <strong>{won(found.trade.receivableOpen)}</strong> —
                지금 남은 금액입니다(기간 합이 아닙니다).
              </li>
            </ul>
          )}

          <h4>QMS 클레임 {found.qmsOff ? "" : found.claims.length}</h4>
          {found.qmsOff ? (
            <p className="muted">QMS를 사용하지 않아 모릅니다.</p>
          ) : found.claims.length === 0 ? (
            <p className="muted">클레임이 없습니다.</p>
          ) : (
            <ul>
              {found.claims.map((claim) => (
                <li key={claim.claimNo}>
                  {claim.receivedOn} {claim.claimNo} · {claim.itemCode}
                  {claim.lotNo && ` · ${claim.lotNo}`}{" "}
                  <Badge tone={claim.severity === "MINOR" ? "normal" : "issue"}>
                    {SEVERITY[claim.severity] ?? claim.severity}
                  </Badge>{" "}
                  {claim.status}
                </li>
              ))}
            </ul>
          )}

          <h4>TMS 배송 {found.tmsOff ? "" : found.deliveries.length}</h4>
          {found.tmsOff ? (
            <p className="muted">TMS를 사용하지 않아 모릅니다.</p>
          ) : found.deliveries.length === 0 ? (
            <p className="muted">끝난 배송이 없습니다.</p>
          ) : (
            <ul>
              {found.deliveries.slice(0, 10).map((row) => (
                <li key={row.shipmentOrderNo}>
                  {row.shipmentOrderNo} · {row.status}
                  {row.receiverName && ` · 받은 분 ${row.receiverName}`}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  );
}
