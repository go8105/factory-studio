// PD-04 BOM 전개·역전개·비교 — 모두 조회 계산 (DSN-24 F12·F13).
// 아무것도 저장하지 않는다. 전개는 하위 품목의 **배포 리비전**을 따라가고, 배포본이 없는
// 자리에서 멈춘다 — 작업 중 리비전을 몰래 쓰지 않는다.
import { useState } from "react";
import {
  Badge,
  DataTable,
  EmptyState,
  ErrorNotice,
  PageTitle,
  type Column,
} from "../shared/components";
import { RefSelect } from "../shared/master";
import {
  CHANGE_LABEL,
  CHANGE_TONE,
  MODULE_OFF,
  PickerBar,
  REV_LABEL,
  REV_TONE,
  moduleOff,
  useLists,
  usePicker,
  type Compare,
  type CompareRow,
  type Explode,
  type ExplodeRow,
  type WhereUsed,
} from "./common";

type Tab = "down" | "up" | "diff";
const TABS: [Tab, string][] = [
  ["down", "전개"],
  ["up", "역전개"],
  ["diff", "리비전 비교"],
];

export function ExplodeScreen() {
  const [tab, setTab] = useState<Tab>("down");
  const picker = usePicker();
  const [rightId, setRightId] = useState<number | null>(null);

  const down = useLists<[Explode]>(
    tab === "down" && picker.revisionId
      ? [`/part-revisions/${picker.revisionId}/explode`]
      : [],
  );
  const up = useLists<[WhereUsed[]]>(
    tab === "up" && picker.partId ? [`/parts/${picker.partId}/where-used`] : [],
  );
  const diff = useLists<[Compare]>(
    tab === "diff" && picker.revisionId && rightId
      ? [`/bom-compare?left=${picker.revisionId}&right=${rightId}`]
      : [],
  );
  const error = down.error ?? up.error ?? diff.error;

  if (moduleOff(error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );

  const tree = tab === "down" ? down.data?.[0] : undefined;
  const used = tab === "up" ? (up.data?.[0] ?? []) : [];
  const compared = tab === "diff" ? diff.data?.[0] : undefined;

  const treeColumns: Column<ExplodeRow>[] = [
    {
      key: "id",
      label: "부품",
      // 단계는 들여쓰기로 보인다 — 트리 표지만 표의 정렬은 그대로 둔다.
      render: (r) => (
        <span style={{ paddingLeft: `${(r.level - 1) * 16}px` }}>
          {r.level > 1 ? "└ " : ""}
          {r.partNo}
        </span>
      ),
    },
    { key: "name", label: "품명" },
    { key: "level", label: "단계" },
    { key: "qty", label: "누계 수량", render: (r) => `${r.qty} ${r.unit}` },
    {
      key: "releasedRev",
      label: "배포본",
      render: (r) =>
        r.releasedRev ? (
          <Badge tone="normal">{r.releasedRev}</Badge>
        ) : (
          <Badge tone="warning">없음 — 여기서 멈춤</Badge>
        ),
    },
    { key: "childCount", label: "하위 줄" },
  ];
  const usedColumns: Column<WhereUsed>[] = [
    { key: "level", label: "단계" },
    { key: "partNo", label: "상위 부품" },
    { key: "name", label: "품명" },
    { key: "rev", label: "리비전" },
    {
      key: "status",
      label: "상태",
      render: (r) => (
        <Badge tone={REV_TONE[r.status]}>{REV_LABEL[r.status]}</Badge>
      ),
    },
    { key: "qty", label: "그 줄 수량", render: (r) => `${r.qty} ${r.unit}` },
  ];
  const diffColumns: Column<CompareRow>[] = [
    { key: "partNo", label: "부품" },
    { key: "name", label: "품명" },
    {
      key: "change",
      label: "바뀐 것",
      render: (r) => (
        <Badge tone={CHANGE_TONE[r.change]}>{CHANGE_LABEL[r.change]}</Badge>
      ),
    },
    { key: "leftQty", label: "왼쪽", render: (r) => r.leftQty ?? "—" },
    { key: "rightQty", label: "오른쪽", render: (r) => r.rightQty ?? "—" },
  ];

  return (
    <div className="page-fill">
      <PageTitle
        id="PD-04"
        title="BOM 전개·역전개·비교"
        subtitle="구성을 펼쳐 보고, 어디에 쓰이는지와 리비전 차이를 봅니다"
        help="plm/pd-04"
      />
      <p className="muted">
        세 가지 모두 <strong>조회 계산</strong>이고 아무것도 저장하지 않습니다.
        전개는 하위 품목의 <strong>배포 리비전</strong>을 따라가므로, 배포본이
        없는 자리에서 멈춥니다. 역전개는 작업 중 리비전도 셉니다 — 설계 변경의
        영향을 보려면 그래야 합니다.
      </p>
      <div className="filter-bar" role="tablist" aria-label="전개 방식">
        {TABS.map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            onClick={() => setTab(key)}
          >
            {label}
          </button>
        ))}
      </div>
      <PickerBar
        picker={picker}
        label={tab === "diff" ? "왼쪽 리비전" : "리비전"}
      />
      {tab === "diff" && (
        <div className="filter-bar">
          <RefSelect
            label="오른쪽 리비전"
            value={rightId}
            rows={picker.revisions.map((r) => ({
              id: r.id,
              code: REV_LABEL[r.status],
              name: r.rev,
            }))}
            blank={picker.partId ? "고르세요" : "품목을 먼저 고르세요"}
            onChange={setRightId}
          />
        </div>
      )}
      <ErrorNotice error={error} />

      {tab === "down" &&
        (!tree ? (
          <EmptyState
            reason="품목과 리비전을 고르면 구성을 펼칩니다."
            to="/plm/bom"
            action="E-BOM 편집으로"
          />
        ) : (
          <div className="section-block">
            {tree.blockedCount > 0 && (
              <p role="note" className="muted">
                <strong>{tree.blockedCount}곳에서 멈췄습니다.</strong> 그 부품에
                배포 리비전이 없어 더 내려갈 수 없습니다. 설계 변경(ECO)으로
                배포하면 이어집니다. 최대 {tree.maxLevel}단계까지 펼칩니다.
              </p>
            )}
            <DataTable
              rows={tree.rows}
              columns={treeColumns}
              caption={`${tree.rev} 전개`}
              offset={0}
              total={tree.rows.length}
              limit={tree.rows.length || 1}
              onPage={() => undefined}
              empty={
                <p className="muted">구성이 없습니다. PD-03에서 넣으세요.</p>
              }
            />
          </div>
        ))}

      {tab === "up" &&
        (!picker.partId ? (
          <EmptyState
            reason="품목을 고르면 어디에 쓰이는지 보입니다."
            to="/plm/parts"
            action="설계 품목으로"
          />
        ) : (
          <div className="section-block">
            <DataTable
              rows={used}
              columns={usedColumns}
              caption="역전개"
              offset={0}
              total={used.length}
              limit={used.length || 1}
              onPage={() => undefined}
              empty={
                <p className="muted">
                  이 부품을 쓰는 상위 구성이 없습니다. 맨 위 품목이거나 아직
                  어디에도 넣지 않았습니다.
                </p>
              }
            />
          </div>
        ))}

      {tab === "diff" &&
        (!compared ? (
          <EmptyState
            reason="품목과 리비전 둘을 고르면 차이를 봅니다."
            to="/plm/parts"
            action="설계 품목으로"
          />
        ) : (
          <div className="section-block">
            <p className="muted">
              왼쪽 {compared.left.rev} · 오른쪽 {compared.right.rev} — 같은 줄은
              보여 주지 않습니다.
            </p>
            <DataTable
              rows={compared.rows}
              columns={diffColumns}
              caption="리비전 비교"
              offset={0}
              total={compared.rows.length}
              limit={compared.rows.length || 1}
              onPage={() => undefined}
              empty={<p className="muted">구성이 같습니다.</p>}
            />
          </div>
        ))}
    </div>
  );
}
