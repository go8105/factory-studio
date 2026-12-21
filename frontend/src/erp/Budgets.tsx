// E-42 예산·실적 (DSN-11 F84). 예산은 저장하고 실적은 확정 전표에서 그때그때 센다.
import { useState } from "react";
import {
  Badge,
  DataTable,
  ErrorNotice,
  Loading,
  PageTitle,
} from "../shared/components";
import { ModuleOff, moduleOff, today, useLists, useSend, won } from "./common";

type Budget = {
  id: number;
  budgetYear: string;
  version: number;
  status: "draft" | "confirmed" | "superseded";
  lineCount: number;
  totalAmount: string;
};
type Line = {
  id: number;
  budgetMonth: string;
  departmentId: number;
  departmentCode: string;
  departmentName: string;
  accountId: number;
  accountCode: string;
  accountName: string;
  amount: string;
  actualAmount: string;
  diff: string;
};
type Detail = Budget & {
  lines: Line[];
  actualTotal: string;
  diffTotal: string;
  useRate: string | null;
};
type Named = { id: number; code?: string; name?: string };
type Account = { id: number; accountCode: string; accountName: string };
type Draft = {
  budgetMonth: string;
  departmentId: number;
  accountId: number;
  amount: string;
};
const STATUS: Record<string, [string, "normal" | "warning" | "issue"]> = {
  draft: ["작성 중", "warning"],
  confirmed: ["확정", "normal"],
  superseded: ["대체됨", "issue"],
};

export function Budgets() {
  const [picked, setPicked] = useState<number>();
  const [edit, setEdit] = useState<Draft[]>();
  const [done, setDone] = useState<string>();
  const { data, error, reload } = useLists<[Budget[], Named[], Account[]]>([
    "/budgets",
    "/departments?limit=200",
    "/accounts?limit=200",
  ]);
  const chosen = useLists<[Detail]>(picked ? [`/budgets/${picked}`] : []);
  const budgets = data?.[0];
  const departments = data?.[1] ?? [];
  const accounts = data?.[2] ?? [];
  const detail = chosen.data?.[0] as unknown as Detail | undefined;
  const {
    send,
    pending,
    error: saveError,
  } = useSend(() => {
    reload();
    chosen.reload();
  });
  if (moduleOff(error)) return <ModuleOff />;

  async function create() {
    const made = await send<{ id: number; version: number; copied: number }>(
      "/budgets",
      "POST",
      { year: detail?.budgetYear ?? today().slice(0, 4) },
    );
    if (made) {
      setPicked(made.id);
      setEdit(undefined);
      setDone(
        `v${made.version}을 만들었습니다. 직전 확정본에서 ${made.copied}줄을 가져왔습니다.`,
      );
    }
  }

  async function save() {
    if (!detail || !edit) return;
    const saved = await send(`/budgets/${detail.id}/lines`, "PUT", {
      lines: edit,
    });
    if (saved) {
      setEdit(undefined);
      setDone(`명세 ${edit.length}줄을 저장했습니다.`);
    }
  }

  async function confirm() {
    if (!detail) return;
    const body = await send(`/budgets/${detail.id}/confirm`, "POST");
    if (body) setDone("확정했습니다. 이전 확정본은 대체됨이 됩니다.");
  }

  async function remove() {
    if (!detail) return;
    const gone = await send(`/budgets/${detail.id}`, "DELETE");
    if (gone !== undefined) {
      setPicked(undefined);
      setEdit(undefined);
      setDone("작성 중인 예산을 지웠습니다.");
    }
  }

  function startEdit() {
    setEdit(
      (detail?.lines ?? []).map((l) => ({
        budgetMonth: l.budgetMonth,
        departmentId: l.departmentId,
        accountId: l.accountId,
        amount: l.amount,
      })),
    );
  }

  const rows = (edit ?? detail?.lines ?? []).map((line, index) => ({
    ...line,
    id: index,
  }));

  return (
    <div className="page-fill">
      <PageTitle
        id="E-42"
        title="예산·실적"
        help="erp/e-42"
        actions={
          <span className="row-actions">
            <button
              type="button"
              disabled={pending}
              onClick={() => void create()}
            >
              새 버전
            </button>
          </span>
        }
      />
      <p className="muted" role="note">
        예산은 부서·계정·월마다 한 줄입니다.{" "}
        <strong>확정한 예산은 고치지 않고</strong> 수정 예산은 새 버전이며, 새
        버전을 만들면 직전 확정본의 명세를 복사해 옵니다. 실적은{" "}
        <strong>확정 전표에서 그때그때 셉니다</strong> — 차변 양수라 쓴 만큼
        쌓이고, 환입이 크면 음수가 나옵니다.
      </p>
      <ErrorNotice error={error} retry={reload} />
      <ErrorNotice error={saveError} />
      {done && <p role="status">{done}</p>}
      {!budgets ? (
        <Loading />
      ) : (
        <div className="split-view fill">
          <section className="section-block fill">
            <DataTable
              rows={budgets}
              columns={[
                { key: "budgetYear", label: "연도" },
                {
                  key: "version",
                  label: "버전",
                  render: (r) => `v${r.version}`,
                },
                {
                  key: "status",
                  label: "상태",
                  render: (r) => (
                    <Badge tone={STATUS[r.status][1]}>
                      {STATUS[r.status][0]}
                    </Badge>
                  ),
                },
                { key: "lineCount", label: "명세" },
                {
                  key: "totalAmount",
                  label: "예산 합계",
                  render: (r) => won(r.totalAmount),
                },
                {
                  key: "id",
                  label: "관리",
                  render: (r) => (
                    <button
                      type="button"
                      className="link-button"
                      onClick={() => {
                        setPicked(r.id);
                        setEdit(undefined);
                      }}
                    >
                      보기
                    </button>
                  ),
                },
              ]}
              caption="예산 버전"
              offset={0}
              total={budgets.length}
              limit={budgets.length || 1}
              onPage={() => undefined}
              empty="예산이 없습니다. 새 버전을 만드세요."
            />
          </section>
          {detail && (
            <section className="section-block fill">
              <div className="section-heading">
                <h2>
                  {detail.budgetYear} v{detail.version} 명세
                </h2>
                <strong>
                  예산 {won(detail.totalAmount)} · 실적{" "}
                  {won(detail.actualTotal)}
                  {detail.useRate !== null && ` (${detail.useRate}%)`}
                </strong>
              </div>
              {detail.status === "draft" && (
                <p className="row-actions">
                  {edit ? (
                    <>
                      <button
                        type="button"
                        disabled={pending}
                        onClick={() => void save()}
                      >
                        명세 저장
                      </button>
                      <button
                        type="button"
                        className="secondary"
                        onClick={() => setEdit(undefined)}
                      >
                        취소
                      </button>
                      <button
                        type="button"
                        className="link-button"
                        onClick={() =>
                          setEdit([
                            ...edit,
                            {
                              budgetMonth: `${detail.budgetYear}-01`,
                              departmentId: departments[0]?.id ?? 0,
                              accountId: accounts[0]?.id ?? 0,
                              amount: "0",
                            },
                          ])
                        }
                      >
                        줄 추가
                      </button>
                    </>
                  ) : (
                    <>
                      <button type="button" onClick={startEdit}>
                        명세 편집
                      </button>
                      <button
                        type="button"
                        disabled={pending}
                        onClick={() => void confirm()}
                      >
                        확정
                      </button>
                      <button
                        type="button"
                        className="link-button"
                        disabled={pending}
                        onClick={() => void remove()}
                      >
                        삭제
                      </button>
                    </>
                  )}
                </p>
              )}
              {edit ? (
                <table className="data-table">
                  <caption>예산 명세 편집</caption>
                  <thead>
                    <tr>
                      <th>월</th>
                      <th>부서</th>
                      <th>계정</th>
                      <th>예산</th>
                      <th>관리</th>
                    </tr>
                  </thead>
                  <tbody>
                    {edit.map((line, index) => (
                      <tr key={index}>
                        <td>
                          <input
                            type="month"
                            aria-label={`${index + 1}번째 줄 월`}
                            value={line.budgetMonth}
                            onChange={(e) =>
                              setEdit(
                                edit.map((x, i) =>
                                  i === index
                                    ? { ...x, budgetMonth: e.target.value }
                                    : x,
                                ),
                              )
                            }
                          />
                        </td>
                        <td>
                          <select
                            aria-label={`${index + 1}번째 줄 부서`}
                            value={line.departmentId}
                            onChange={(e) =>
                              setEdit(
                                edit.map((x, i) =>
                                  i === index
                                    ? {
                                        ...x,
                                        departmentId: Number(e.target.value),
                                      }
                                    : x,
                                ),
                              )
                            }
                          >
                            {departments.map((d) => (
                              <option key={d.id} value={d.id}>
                                {d.code} {d.name}
                              </option>
                            ))}
                          </select>
                        </td>
                        <td>
                          <select
                            aria-label={`${index + 1}번째 줄 계정`}
                            value={line.accountId}
                            onChange={(e) =>
                              setEdit(
                                edit.map((x, i) =>
                                  i === index
                                    ? {
                                        ...x,
                                        accountId: Number(e.target.value),
                                      }
                                    : x,
                                ),
                              )
                            }
                          >
                            {accounts.map((a) => (
                              <option key={a.id} value={a.id}>
                                {a.accountCode} {a.accountName}
                              </option>
                            ))}
                          </select>
                        </td>
                        <td>
                          <input
                            aria-label={`${index + 1}번째 줄 예산`}
                            value={line.amount}
                            onChange={(e) =>
                              setEdit(
                                edit.map((x, i) =>
                                  i === index
                                    ? { ...x, amount: e.target.value }
                                    : x,
                                ),
                              )
                            }
                          />
                        </td>
                        <td>
                          <button
                            type="button"
                            className="link-button"
                            onClick={() =>
                              setEdit(edit.filter((_, i) => i !== index))
                            }
                          >
                            빼기
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <DataTable
                  rows={rows as (Line & { id: number })[]}
                  columns={[
                    { key: "budgetMonth", label: "월" },
                    {
                      key: "departmentCode",
                      label: "부서",
                      render: (r) => `${r.departmentCode} ${r.departmentName}`,
                    },
                    {
                      key: "accountCode",
                      label: "계정",
                      render: (r) => `${r.accountCode} ${r.accountName}`,
                    },
                    {
                      key: "amount",
                      label: "예산",
                      render: (r) => won(r.amount),
                    },
                    {
                      key: "actualAmount",
                      label: "실적",
                      render: (r) => won(r.actualAmount),
                    },
                    {
                      key: "diff",
                      label: "남은 예산",
                      render: (r) => (
                        <strong>
                          {Number(r.diff) < 0 ? (
                            <Badge tone="issue">{won(r.diff)}</Badge>
                          ) : (
                            won(r.diff)
                          )}
                        </strong>
                      ),
                    },
                  ]}
                  caption="부서·계정·월별 예산과 실적"
                  offset={0}
                  total={rows.length}
                  limit={rows.length || 1}
                  onPage={() => undefined}
                  empty="명세가 없습니다."
                />
              )}
            </section>
          )}
        </div>
      )}
    </div>
  );
}
