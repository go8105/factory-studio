// CR-03 고객사 — 고객사와 그 담당자 (DSN-25 F02·F03·F05·Q1).
// **고객사는 CRM이 소유한다.** ERP 거래처 코드는 ERP가 "CRM에서 가져오기"로 거래처를 만든
// 뒤에 붙는 칸이라 여기서 적지 않는다 — 보여 주기만 한다.
// 고객 360(ERP·QMS·TMS·등급)은 상세 패널 아래에 붙는다 — 읽기만 한다.
import { useState } from "react";
import {
  Badge,
  DataTable,
  DetailPanel,
  ErrorNotice,
  Field,
  Loading,
  type Column,
} from "../shared/components";
import { useApiLists } from "../shared/hooks";
import { Customer360 } from "./Customer360";
import { PartnerLinks } from "./PartnerLinks";
import {
  CODE_PATTERN,
  MasterScreen,
  RefSelect,
  type MasterSpec,
} from "../shared/master";
import {
  CRM,
  MODULE_OFF,
  fieldErrors,
  useLists,
  useSend,
  type Account,
  type Contact,
  type SalesRep,
} from "./common";

type Draft = {
  code: string;
  name: string;
  industry: string;
  businessNo: string;
  address: string;
  tags: string;
  repId: number | null;
  isActive: boolean;
};
const BLANK_CONTACT = {
  name: "",
  title: "",
  phone: "",
  email: "",
  isPrimary: false,
};

export function Accounts() {
  const [selected, setSelected] = useState<Account>();
  const [reload, setReload] = useState(0);
  const [contact, setContact] = useState(BLANK_CONTACT);
  const { data } = useApiLists<[SalesRep[]]>(CRM, ["/sales-reps?limit=200"]);
  const reps = data?.[0];

  const loaded = useLists<[Contact[]]>(
    selected ? [`/accounts/${selected.id}/contacts`] : [],
  );
  const { send, pending, error: saveError } = useSend(loaded.reload);
  const errors = fieldErrors(saveError);
  const contacts = selected ? (loaded.data?.[0] ?? []) : [];

  const spec: MasterSpec<Account, Draft> = {
    id: "CR-03",
    title: "고객사",
    subtitle: "거래처가 되기 전의 고객을 CRM이 소유합니다",
    help: "crm/cr-03",
    base: `${CRM}/accounts`,
    search: true,
    blank: {
      code: "",
      name: "",
      industry: "",
      businessNo: "",
      address: "",
      tags: "",
      repId: null,
      isActive: true,
    },
    filter: { label: "사용 중만", query: "active=true" },
    intro: (
      <p role="note" className="muted">
        <strong>ERP 거래처 코드는 여기서 적지 않습니다.</strong> ERP가 "CRM에서
        가져오기"로 거래처를 만들면 그때 붙습니다(고객사 하나당 거래처 하나).
        비어 있으면 아직 거래가 시작되지 않은 것입니다. 태그는 쉼표로 나눠
        적습니다.
      </p>
    ),
    columns: [
      { key: "code", label: "코드" },
      { key: "name", label: "고객사명" },
      { key: "industry", label: "업종", render: (r) => r.industry ?? "—" },
      {
        key: "erpPartnerCode",
        label: "ERP 거래처",
        render: (r) =>
          r.erpPartnerCode ? (
            <Badge tone="normal">{r.erpPartnerCode}</Badge>
          ) : (
            <span className="muted">아직 없음</span>
          ),
      },
      { key: "tags", label: "태그", render: (r) => r.tags ?? "—" },
      {
        key: "isActive",
        label: "사용",
        render: (r) => (r.isActive ? "사용" : "사용 안 함"),
      },
      {
        // 공통 MasterScreen이 수정·삭제 칸에 이미 "id"를 쓴다. 같은 key를 두면
        // React가 "두 자식이 같은 key"로 경고한다(PLM-1e에서 겪은 자리).
        key: "repId",
        label: "관리",
        render: (r) => (
          <button
            type="button"
            className="link-button"
            aria-pressed={r.id === selected?.id}
            onClick={() => setSelected(r.id === selected?.id ? undefined : r)}
          >
            담당자
          </button>
        ),
      },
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
        label: "고객사명",
        required: true,
        maxLength: 200,
      },
      { kind: "text", key: "industry", label: "업종(선택)", maxLength: 60 },
      {
        kind: "text",
        key: "businessNo",
        label: "사업자번호(선택)",
        maxLength: 12,
      },
      { kind: "text", key: "address", label: "주소(선택)", maxLength: 300 },
      {
        kind: "text",
        key: "tags",
        label: "태그(선택, 쉼표로 나눔)",
        maxLength: 300,
      },
      { kind: "check", key: "isActive", label: "사용 여부" },
    ],
    extra: (draft, set, fieldError) => (
      <RefSelect
        label="영업 담당자(선택)"
        value={draft.repId}
        rows={reps}
        blank="담당 없음"
        error={fieldError.repId}
        onChange={(repId) => set({ repId })}
      />
    ),
    labels: {
      create: "고객사 등록",
      caption: "고객사",
      emptyReason:
        "고객사가 없습니다. 잠재 고객을 전환하거나 여기서 직접 등록하세요.",
      editTitle: (row) => `${row.name} 수정`,
      deleted: (row) => `삭제했습니다. ${row.name}`,
      moduleOff: MODULE_OFF,
    },
  };

  const columns: Column<Contact>[] = [
    { key: "name", label: "이름" },
    { key: "title", label: "직위", render: (r) => r.title ?? "—" },
    { key: "phone", label: "전화", render: (r) => r.phone ?? "—" },
    { key: "email", label: "메일", render: (r) => r.email ?? "—" },
    {
      key: "isPrimary",
      label: "주 담당",
      render: (r) =>
        r.isPrimary ? (
          <Badge tone="normal">주 담당</Badge>
        ) : (
          <button
            type="button"
            className="link-button"
            disabled={pending}
            onClick={() =>
              void send(`/contacts/${r.id}`, "PATCH", { isPrimary: true })
            }
          >
            주 담당으로
          </button>
        ),
    },
    {
      key: "id",
      label: "",
      render: (r) => (
        <button
          type="button"
          className="link-button"
          disabled={pending}
          onClick={() => void send(`/contacts/${r.id}`, "DELETE")}
        >
          삭제
        </button>
      ),
    },
  ];

  return (
    <>
      <PartnerLinks onLinked={() => setReload((n) => n + 1)} />
      {/* 코드를 이으면 목록의 거래처 칸이 달라진다 — 공통 화면을 통째로 다시 그린다. */}
      <MasterScreen key={reload} spec={spec} />
      {selected && (
        <DetailPanel
          title={`${selected.code} ${selected.name}`}
          onClose={() => setSelected(undefined)}
        >
          <p className="muted">
            <strong>주 담당자는 한 명입니다.</strong> 다른 사람을 주 담당으로
            세우면 지금 주 담당이 일반으로 내려옵니다.
          </p>
          <ErrorNotice error={saveError} />
          <ErrorNotice error={loaded.error} retry={loaded.reload} />
          {!loaded.data ? (
            !loaded.error && <Loading />
          ) : (
            <DataTable
              rows={contacts}
              columns={columns}
              caption={`${selected.name} 담당자`}
              offset={0}
              total={contacts.length}
              limit={contacts.length || 1}
              onPage={() => undefined}
              empty={
                <p className="muted">담당자가 없습니다. 아래에서 추가하세요.</p>
              }
            />
          )}
          <form
            className="inline-form"
            onSubmit={(event) => {
              event.preventDefault();
              if (!contact.name.trim()) return;
              void send(`/accounts/${selected.id}/contacts`, "POST", {
                name: contact.name.trim(),
                title: contact.title.trim() || null,
                phone: contact.phone.trim() || null,
                email: contact.email.trim() || null,
                isPrimary: contact.isPrimary,
              }).then((done) => done && setContact(BLANK_CONTACT));
            }}
          >
            <Field
              label="이름"
              value={contact.name}
              required
              maxLength={60}
              error={errors.name}
              onChange={(e) => setContact({ ...contact, name: e.target.value })}
            />
            <Field
              label="직위"
              value={contact.title}
              maxLength={60}
              error={errors.title}
              onChange={(e) =>
                setContact({ ...contact, title: e.target.value })
              }
            />
            <Field
              label="전화"
              value={contact.phone}
              maxLength={30}
              error={errors.phone}
              onChange={(e) =>
                setContact({ ...contact, phone: e.target.value })
              }
            />
            <label className="inline-check">
              <input
                type="checkbox"
                checked={contact.isPrimary}
                onChange={(e) =>
                  setContact({ ...contact, isPrimary: e.target.checked })
                }
              />
              주 담당
            </label>
            <button type="submit" disabled={pending || !contact.name.trim()}>
              담당자 추가
            </button>
          </form>
          <Customer360 accountId={selected.id} />
        </DetailPanel>
      )}
    </>
  );
}
