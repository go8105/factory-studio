// CR-08 캠페인 — 전시회·세미나 등과 그 성과 (DSN-25 F41·F42·Q5).
// 대량 메일 발송은 범위 밖이다 — 리드·기회가 어디서 왔는지 세는 곳이다.
// **성과는 조회 계산이고 저장하지 않는다.** 리드가 없으면 전환율은 0%가 아니라 '없음'이다.
import { useState } from "react";
import { DetailPanel, ErrorNotice, Loading } from "../shared/components";
import { CODE_PATTERN, MasterScreen, type MasterSpec } from "../shared/master";
import {
  CRM,
  MODULE_OFF,
  useLists,
  won,
  type Campaign,
  type CampaignKind,
  type Performance,
} from "./common";

type Draft = {
  code: string;
  name: string;
  kind: CampaignKind;
  startOn: string;
  endOn: string;
  budget: string;
};
const KIND_LABEL: Record<CampaignKind, string> = {
  EXHIBITION: "전시회",
  SEMINAR: "세미나",
  WEB: "웹",
  REFERRAL: "소개",
  COLD: "콜드",
  OTHER: "기타",
};

export function Campaigns() {
  const [selected, setSelected] = useState<Campaign>();
  const loaded = useLists<[Performance]>(
    selected ? [`/campaigns/${selected.id}/performance`] : [],
  );
  const found = selected ? loaded.data?.[0] : undefined;

  const spec: MasterSpec<Campaign, Draft> = {
    id: "CR-08",
    title: "캠페인",
    subtitle: "리드와 기회가 어디서 왔는지 셉니다",
    help: "crm/cr-08",
    base: `${CRM}/campaigns`,
    blank: {
      code: "",
      name: "",
      kind: "EXHIBITION",
      startOn: "",
      endOn: "",
      budget: "",
    },
    intro: (
      <p role="note" className="muted">
        <strong>대량 메일 발송은 없습니다.</strong> 캠페인은 리드·기회의 출처를
        묶어 두는 이름이고, 성과는 볼 때마다 다시 셉니다. 리드나 기회가 걸린
        캠페인은 지울 수 없습니다.
      </p>
    ),
    columns: [
      { key: "code", label: "코드" },
      {
        // 공통 MasterScreen이 수정·삭제 칸에 "id"를 쓴다. 성과를 따로 칸으로 두면
        // 같은 key가 둘이 되어 React가 경고한다 — 이름 칸 안에 넣는다.
        key: "name",
        label: "이름",
        render: (r) => (
          <>
            {r.name}{" "}
            <button
              type="button"
              className="link-button"
              aria-pressed={r.id === selected?.id}
              onClick={() => setSelected(r.id === selected?.id ? undefined : r)}
            >
              성과
            </button>
          </>
        ),
      },
      { key: "kind", label: "종류", render: (r) => KIND_LABEL[r.kind] },
      { key: "startOn", label: "시작" },
      { key: "endOn", label: "종료", render: (r) => r.endOn ?? "—" },
      { key: "budget", label: "예산", render: (r) => won(r.budget) },
    ],
    fields: [
      {
        kind: "text",
        key: "code",
        label: "코드",
        required: true,
        maxLength: 30,
        pattern: CODE_PATTERN,
        title: "영문 대문자·숫자로 시작하는 1~30자",
        upper: true,
      },
      {
        kind: "text",
        key: "name",
        label: "이름",
        required: true,
        maxLength: 200,
      },
      { kind: "select", key: "kind", label: "종류", options: KIND_LABEL },
      { kind: "date", key: "startOn", label: "시작일", required: true },
      { kind: "date", key: "endOn", label: "종료일(선택)" },
      { kind: "text", key: "budget", label: "예산(선택)" },
    ],
    labels: {
      create: "캠페인 등록",
      caption: "캠페인",
      emptyReason: "캠페인이 없습니다. 전시회나 세미나를 등록하세요.",
      editTitle: (row) => `${row.name} 수정`,
      deleted: (row) => `삭제했습니다. ${row.name}`,
      moduleOff: MODULE_OFF,
    },
  };

  return (
    <>
      <MasterScreen spec={spec} />
      {selected && (
        <DetailPanel
          title={`${selected.code} ${selected.name} 성과`}
          onClose={() => setSelected(undefined)}
        >
          <p className="muted">
            볼 때마다 다시 셉니다 — 저장하지 않습니다. 수주 금액은 이 캠페인에서
            나온 기회 가운데 <strong>수주한 것</strong>만 더합니다.
          </p>
          <ErrorNotice error={loaded.error} retry={loaded.reload} />
          {!found ? (
            !loaded.error && <Loading />
          ) : (
            <ul>
              <li>
                리드 <strong>{found.leadCount}건</strong> · 전환{" "}
                <strong>{found.convertedCount}건</strong>
              </li>
              <li>
                전환율{" "}
                <strong>
                  {found.conversionRate === null
                    ? "없음 (아직 리드가 없습니다)"
                    : `${found.conversionRate}%`}
                </strong>
              </li>
              <li>
                영업 기회 <strong>{found.opportunityCount}건</strong>
              </li>
              <li>
                수주 금액 <strong>{won(found.wonAmount)}</strong>
              </li>
            </ul>
          )}
        </DetailPanel>
      )}
    </>
  );
}
