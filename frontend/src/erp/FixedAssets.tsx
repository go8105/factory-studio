// E-43 고정자산·감가상각 (DSN-11 F85). 상각은 자산·월당 한 건이고 전표가 따라온다.
import { useState } from "react";
import {
  Badge,
  DataTable,
  ErrorNotice,
  Loading,
  PageTitle,
} from "../shared/components";
import { Master, type InputField } from "./Master";
import {
  ModuleOff,
  moduleOff,
  monthsAgo,
  useLists,
  useSend,
  won,
} from "./common";

type Asset = {
  id: number;
  assetNo: string;
  name: string;
  acquiredOn: string;
  acquisitionCost: string;
  salvageAmount: string;
  usefulLifeMonths: number;
  method: "STRAIGHT" | "DECLINING";
  decliningRate: string | null;
  departmentName: string | null;
  status: "active" | "disposed";
  disposedOn: string | null;
  accumulated: string;
  bookValue: string;
};
type Depreciation = {
  id: number;
  assetNo: string;
  assetName: string;
  method: string;
  depreciationMonth: string;
  amount: string;
  entryNo: string | null;
};
const ACCOUNT = {
  path: "/api/v1/erp/accounts",
  code: "accountCode",
  name: "accountName",
};
const fields: InputField[] = [
  { key: "assetNo", label: "자산 번호", maxLength: 30 },
  { key: "name", label: "이름", maxLength: 200 },
  { key: "acquiredOn", label: "취득일", type: "date" },
  { key: "acquisitionCost", label: "취득가", initial: "0" },
  { key: "salvageAmount", label: "잔존가", initial: "0" },
  {
    key: "usefulLifeMonths",
    label: "내용연수(개월)",
    type: "number",
    initial: 60,
  },
  {
    key: "method",
    label: "상각 방법",
    options: [
      ["STRAIGHT", "정액법"],
      ["DECLINING", "정률법"],
    ],
    initial: "STRAIGHT",
  },
  { key: "decliningRate", label: "상각률(정률법만)", nullable: true },
  { key: "assetAccountId", label: "자산 계정", lookup: ACCOUNT },
  { key: "expenseAccountId", label: "상각비 계정", lookup: ACCOUNT },
  { key: "accumulatedAccountId", label: "상각누계 계정", lookup: ACCOUNT },
  {
    key: "departmentId",
    label: "부서",
    nullable: true,
    lookup: { path: "/api/v1/erp/departments", code: "code", name: "name" },
  },
  {
    key: "status",
    label: "상태",
    options: [
      ["active", "사용 중"],
      ["disposed", "처분"],
    ],
    initial: "active",
  },
  { key: "disposedOn", label: "처분일", type: "date", nullable: true },
];

export function FixedAssets() {
  const [month, setMonth] = useState(monthsAgo(1).slice(0, 7));
  const [done, setDone] = useState<string>();
  const { data, error, reload } = useLists<[Asset[], Depreciation[]]>([
    "/asset-summary",
    "/depreciations",
  ]);
  const { send, pending, error: saveError } = useSend(reload);
  // 자산을 등록·수정하면 Master 밖의 요약·이력도 달라진다. 같이 다시 태운다.
  const [stamp, setStamp] = useState(0);
  if (moduleOff(error)) return <ModuleOff />;
  const assets = data?.[0];
  const history = data?.[1] ?? [];

  async function run() {
    const body = await send<{
      created: number;
      skipped: number;
      amount: string;
    }>("/depreciations/run", "POST", { month });
    if (body) {
      setStamp((n) => n + 1);
      setDone(
        `${month} 상각 ${body.created}건(${won(body.amount)})을 기록했습니다.` +
          (body.skipped
            ? ` 이미 상각한 ${body.skipped}건은 건너뛰었습니다.`
            : ""),
      );
    }
  }

  return (
    <div className="page-fill">
      <PageTitle
        id="E-43"
        title="고정자산·감가상각"
        help="erp/e-43"
        actions={
          <span className="row-actions">
            <label>
              상각 월
              <input
                type="month"
                value={month}
                onChange={(e) => setMonth(e.target.value)}
              />
            </label>
            <button
              type="button"
              disabled={pending || !month}
              onClick={() => void run()}
            >
              상각 실행
            </button>
          </span>
        }
      />
      <p className="muted" role="note">
        상각은 <strong>자산·월당 한 건</strong>이고 같은 달을 다시 돌려도 더
        쌓이지 않습니다. <strong>달 단위로만 셉니다</strong> — 취득한 달은
        며칠을 썼든 한 달치입니다. 누계는 취득가 − 잔존가에서 멈추고, 처분한
        자산은 처분한 달까지만 상각합니다. 전표는 자동 분개를 타고, 규칙이
        없거나 그 달이 마감됐으면 기록만 남고 E-31에 사유가 남습니다.
      </p>
      <ErrorNotice error={error} retry={reload} />
      <ErrorNotice error={saveError} />
      {done && <p role="status">{done}</p>}
      {!assets ? (
        <Loading />
      ) : (
        <>
          <DataTable
            rows={assets}
            columns={[
              { key: "assetNo", label: "자산 번호" },
              { key: "name", label: "이름" },
              { key: "acquiredOn", label: "취득일" },
              {
                key: "method",
                label: "방법",
                render: (r) =>
                  r.method === "STRAIGHT"
                    ? "정액법"
                    : `정률법 ${Number(r.decliningRate ?? 0) * 100}%`,
              },
              {
                key: "acquisitionCost",
                label: "취득가",
                render: (r) => won(r.acquisitionCost),
              },
              {
                key: "accumulated",
                label: "상각누계",
                render: (r) => won(r.accumulated),
              },
              {
                key: "bookValue",
                label: "장부가",
                render: (r) => <strong>{won(r.bookValue)}</strong>,
              },
              {
                key: "status",
                label: "상태",
                render: (r) =>
                  r.status === "disposed" ? (
                    <Badge tone="issue">처분 {r.disposedOn}</Badge>
                  ) : (
                    <Badge>사용 중</Badge>
                  ),
              },
            ]}
            caption="고정자산 요약"
            offset={0}
            total={assets.length}
            limit={assets.length || 1}
            onPage={() => undefined}
            empty="등록한 자산이 없습니다."
          />
          <div className="section-heading">
            <h2>상각 이력</h2>
            <strong>
              {won(
                String(history.reduce((sum, r) => sum + Number(r.amount), 0)),
              )}
            </strong>
          </div>
          <DataTable
            rows={history}
            columns={[
              { key: "depreciationMonth", label: "상각 월" },
              {
                key: "assetNo",
                label: "자산",
                render: (r) => `${r.assetNo} ${r.assetName}`,
              },
              { key: "amount", label: "상각액", render: (r) => won(r.amount) },
              {
                key: "entryNo",
                label: "전표",
                render: (r) =>
                  r.entryNo ?? <Badge tone="warning">미반영</Badge>,
              },
            ]}
            caption="월별 상각"
            offset={0}
            total={history.length}
            limit={history.length || 1}
            onPage={() => undefined}
            empty="아직 상각한 달이 없습니다. 달을 고르고 상각 실행을 누르세요."
          />
          <Master
            key={stamp}
            embedded
            id="E-43"
            title="고정자산"
            path="/api/v1/erp/fixed-assets"
            fields={fields}
            columns={[
              "assetNo",
              "name",
              "acquiredOn",
              "acquisitionCost",
              "method",
            ]}
          />
        </>
      )}
    </div>
  );
}
