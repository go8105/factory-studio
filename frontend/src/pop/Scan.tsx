// 스캔 화면 열셋 T-03~T-15 (DSN-22 F11~F26). **화면 하나당 코드 하나가 아니다** —
// K 패턴은 "스캔 → 확인 → 값 입력 → 확정" 하나뿐이고, 화면마다 다른 것은 아래 `SPECS`의
// 선언뿐이다. 생산과 창고의 차이도 선언 하나(`mode`)다.
import { useState } from "react";
import { ErrorNotice, Loading, PageTitle } from "../shared/components";
import {
  clock,
  type Entry,
  type EntryKind,
  entryLabel,
  type Lookups,
  type Mode,
  ModuleOff,
  moduleOff,
  type ScanResult,
  type Session,
  type Task,
  type Terminal,
  useLists,
  useSend,
} from "./common";
import { Keypad, ScanField, Station as Shell, useTerminal } from "./terminal";

type Extra =
  | { kind: "scan"; name: string; label: string }
  | { kind: "qty"; name: string; label: string }
  | {
      kind: "pick";
      name: string;
      label: string;
      from: keyof Lookups | "timing" | "shortage";
    }
  | { kind: "defects" }
  | { kind: "inspect" }
  /** 이 스캔이 걸린 열린 지시를 고른다(창고). 하나뿐이면 스캔할 때 이미 골라져 있다. */
  | { kind: "task"; label: string }
  /** 실사 명세: 그 위치에서 셀 줄마다 수량 칸 하나. */
  | { kind: "count" };

export type ScanSpec = {
  id: string;
  title: string;
  /** 단말 모드. 스캔·확정은 이 모드를 보고 MES로 갈지 WMS로 갈지 정한다. */
  mode: Mode;
  scanLabel: string;
  /** 스캔한 값이 들어갈 칸. 확정 때 서버가 이 값을 다시 확인한다. */
  primary:
    "lotNo" | "packingNo" | "equipmentCode" | "itemCode" | "locationCode";
  kinds: { kind: EntryKind; extras: Extra[] }[];
  hint: string;
};

const TIMING = [
  { code: "FIRST", name: "초물" },
  { code: "MIDDLE", name: "중물" },
  { code: "LAST", name: "종물" },
];
// 예정보다 적게 받으면 WMS가 사유를 요구한다. 핸디 단말에서 한국어를 치게 하지 않는다 —
// 코드가 곧 적히는 문장이다(WMS는 자유 글자를 받는다).
const SHORTAGE = [
  { code: "파손·불량", name: "파손·불량" },
  { code: "미입고", name: "미입고" },
  { code: "거래처 출하 부족", name: "출하 부족" },
];

export const SPECS: Record<string, ScanSpec> = {
  arrive: {
    id: "T-03",
    title: "공정 입고",
    mode: "PRODUCTION",
    scanLabel: "LOT 라벨",
    primary: "lotNo",
    kinds: [{ kind: "ARRIVE", extras: [] }],
    hint: "LOT이 이 공정에 도착했다는 기록입니다. 다음 공정이 무엇인지는 MES가 정합니다.",
  },
  work: {
    id: "T-04",
    title: "작업 시작·완료",
    mode: "PRODUCTION",
    scanLabel: "LOT 라벨",
    primary: "lotNo",
    kinds: [
      {
        kind: "START",
        extras: [
          {
            kind: "pick",
            name: "equipmentCode",
            label: "설비",
            from: "equipments",
          },
        ],
      },
      {
        kind: "COMPLETE",
        extras: [
          { kind: "qty", name: "goodQty", label: "양품" },
          { kind: "qty", name: "defectQty", label: "불량" },
          { kind: "defects" },
        ],
      },
    ],
    hint: "LOT 상태에 따라 할 수 있는 것만 단추로 나옵니다. 양품 + 불량은 투입 수량과 같아야 합니다.",
  },
  issue: {
    id: "T-05",
    title: "자재 투입",
    mode: "PRODUCTION",
    scanLabel: "작업 LOT 라벨",
    primary: "lotNo",
    kinds: [
      {
        kind: "ISSUE",
        extras: [
          { kind: "scan", name: "barcodeValue", label: "자재 LOT" },
          { kind: "qty", name: "qty", label: "투입 수량" },
        ],
      },
    ],
    hint: "자재 LOT을 찍으면 품목은 MES가 찾습니다. BOM에 없는 자재는 가져오기에서 거부됩니다.",
  },
  pack: {
    id: "T-06",
    title: "패킹",
    mode: "PRODUCTION",
    scanLabel: "LOT 라벨",
    primary: "lotNo",
    kinds: [
      {
        kind: "PACK",
        extras: [
          { kind: "scan", name: "packingNo", label: "박스 번호" },
          { kind: "qty", name: "qty", label: "담는 수량" },
        ],
      },
    ],
    hint: "열린 BOX에만 담습니다. LOT의 최종 양품보다 많이 담으면 가져오기에서 거부됩니다.",
  },
  receipt: {
    id: "T-07",
    title: "완제품 입고",
    mode: "PRODUCTION",
    scanLabel: "팔레트 번호",
    primary: "packingNo",
    kinds: [{ kind: "RECEIVE", extras: [] }],
    hint: "닫힌 PALLET만 입고합니다. 하위 BOX가 하나라도 열려 있으면 거부됩니다.",
  },
  downtime: {
    id: "T-08",
    title: "비가동",
    mode: "PRODUCTION",
    scanLabel: "설비 바코드",
    primary: "equipmentCode",
    kinds: [
      {
        kind: "DOWNTIME",
        extras: [
          {
            kind: "pick",
            name: "reasonCode",
            label: "사유",
            from: "reasonCodes",
          },
        ],
      },
    ],
    hint: "같은 설비에 진행 중인 비가동이 있으면 그것을 끝냅니다. 없으면 새로 시작합니다.",
  },
  inspection: {
    id: "T-09",
    title: "공정 검사",
    mode: "PRODUCTION",
    scanLabel: "LOT 라벨",
    primary: "lotNo",
    kinds: [
      {
        kind: "INSPECT",
        extras: [
          { kind: "pick", name: "reasonCode", label: "시점", from: "timing" },
          { kind: "inspect" },
        ],
      },
    ],
    hint: "현장은 측정값만 넣습니다. 합격·불합격 판정은 MES가 자기 기준값으로 다시 계산합니다.",
  },
  receiving: {
    id: "T-10",
    title: "입고 검수",
    mode: "WAREHOUSE",
    scanLabel: "품목 바코드",
    primary: "itemCode",
    kinds: [
      {
        kind: "RECEIVE",
        extras: [
          { kind: "task", label: "입고 예정" },
          { kind: "qty", label: "합격 수량", name: "qty" },
          { kind: "pick", name: "note", label: "부족 사유", from: "shortage" },
        ],
      },
    ],
    hint: "예정보다 적게 받으면 모자란 만큼이 부족분이 되고, 사유를 함께 골라야 합니다. 예정의 줄이 다 차면 WMS가 검수를 확정합니다.",
  },
  putaway: {
    id: "T-11",
    title: "적치",
    mode: "WAREHOUSE",
    scanLabel: "LOT 라벨",
    primary: "lotNo",
    kinds: [
      {
        kind: "PUTAWAY",
        extras: [
          { kind: "task", label: "적치 작업" },
          { kind: "scan", name: "toLocationCode", label: "보관 위치" },
        ],
      },
    ],
    hint: "검수를 마치면 WMS가 적치 작업을 냅니다. 같은 창고의 일반(NORMAL) 위치에만 둘 수 있습니다.",
  },
  picking: {
    id: "T-12",
    title: "피킹",
    mode: "WAREHOUSE",
    scanLabel: "LOT 라벨",
    primary: "lotNo",
    kinds: [
      {
        kind: "PICK",
        extras: [
          { kind: "task", label: "피킹 지시" },
          { kind: "qty", label: "피킹 수량", name: "qty" },
          { kind: "scan", name: "toLocationCode", label: "출고 위치" },
        ],
      },
    ],
    hint: "지시 수량보다 많이 집을 수 없습니다. 지시의 줄이 다 차면 WMS가 피킹을 확정합니다.",
  },
  issuing: {
    id: "T-13",
    title: "생산 불출",
    mode: "WAREHOUSE",
    scanLabel: "자재 LOT 라벨",
    primary: "lotNo",
    kinds: [
      {
        kind: "ISSUE",
        extras: [
          { kind: "task", label: "불출 요청" },
          { kind: "qty", label: "불출 수량", name: "qty" },
        ],
      },
    ],
    hint: "어느 LOT을 내보낼지는 WMS가 선입선출로 고릅니다. 찍은 LOT은 그 자재가 맞는지 보는 데 씁니다.",
  },
  counting: {
    id: "T-14",
    title: "실사",
    mode: "WAREHOUSE",
    scanLabel: "위치 바코드",
    primary: "locationCode",
    kinds: [{ kind: "COUNT", extras: [{ kind: "count" }] }],
    hint: "장부 수량은 보여 주지 않습니다 — 보면 그대로 적게 되고, 그러면 실사가 아닙니다.",
  },
  moving: {
    id: "T-15",
    title: "위치 이동",
    mode: "WAREHOUSE",
    scanLabel: "LOT 라벨",
    primary: "lotNo",
    kinds: [
      {
        kind: "MOVE",
        extras: [
          { kind: "scan", name: "locationCode", label: "출발 위치" },
          { kind: "scan", name: "toLocationCode", label: "도착 위치" },
          { kind: "qty", label: "수량", name: "qty" },
        ],
      },
    ],
    hint: "실사 중인 위치와 마감한 달에는 재고를 옮길 수 없습니다.",
  },
};

const EMPTY: Lookups = { equipments: [], defectCodes: [], reasonCodes: [] };
const qty = (value: string) => Number(value).toLocaleString("ko-KR");
// numeric 칸은 꼬리 0을 달고 온다(10.1000). 현장 화면에서는 떼고 보여 준다.
const limit = (value: string | null) =>
  value === null ? "" : String(Number(value));
// 현장 화면에 영어 상태값을 그대로 두지 않는다. 모르는 값은 그대로 보여 준다.
const KIND: Record<string, string> = {
  LOT: "LOT",
  BOX: "박스",
  PALLET: "팔레트",
  WORK_ORDER: "작업지시",
  WORKER: "작업자",
  EQUIPMENT: "설비",
  LOCATION: "위치",
  ITEM: "품목",
  MATERIAL_LOT: "자재 LOT",
};
const STATE: Record<string, string> = {
  ready: "대기",
  in_progress: "진행 중",
  completed: "완료",
  released: "발행됨",
  open: "열림",
  closed: "닫힘",
  received: "입고됨",
  shipped: "출하됨",
  true: "사용 중",
  false: "사용 안 함",
  AVAILABLE: "사용 가능",
  HOLD: "보류",
  EXPIRED: "만료",
};

function Result({ entry }: { entry: Entry }) {
  const done = entry.importResult;
  if (!done) return <span className="muted">대기</span>;
  if (done.result === "APPLIED") return <span>반영됨</span>;
  return <span className="pop-reject">거부 — {done.rejectReason}</span>;
}

export function ScanScreen({ spec }: { spec: ScanSpec }) {
  const { data, error, reload } = useLists<[Terminal[]]>([
    "/terminals?limit=200",
  ]);
  const terminals = (data?.[0] ?? []).filter(
    (t) => t.isActive && t.mode === spec.mode,
  );
  const [terminal, setTerminal] = useTerminal(terminals.map((t) => t.code));
  const live = useLists<[Session | null, Lookups, Entry[]]>(
    terminal
      ? [
          `/sessions/current?terminal=${terminal}`,
          `/lookups?terminal=${terminal}`,
          `/entries?terminal=${terminal}&limit=5`,
        ]
      : [],
  );
  const session = live.data?.[0] as unknown as Session | null | undefined;
  const codes = (live.data?.[1] as unknown as Lookups) ?? EMPTY;
  const recent = (live.data?.[2] ?? []) as Entry[];
  const { send, pending, error: saveError } = useSend(() => live.reload());
  const [code, setCode] = useState("");
  const [scanned, setScanned] = useState<ScanResult>();
  const [values, setValues] = useState<Record<string, string>>({});
  const [lines, setLines] = useState<Record<string, string>>({});
  const [picked, setPicked] = useState<EntryKind>();
  const [focus, setFocus] = useState<string>();
  const [second, setSecond] = useState<Record<string, ScanResult>>({});
  const [done, setDone] = useState<string>();
  if (moduleOff(error)) return <ModuleOff />;

  const here = terminals.find((t) => t.code === terminal);
  const ready = scanned && scanned.result !== "REJECT";
  const offered = spec.kinds.filter(
    (k) => !scanned || scanned.allowed.includes(k.kind),
  );
  const chosen = offered.find((k) => k.kind === picked) ?? offered[0];
  const items = scanned?.plan?.inspectionItems ?? [];
  // 보조 스캔이 거부되면 확정을 막는다 — 오투입은 가져오기까지 끌고 가지 않는다.
  const blocked = Object.values(second).some((one) => one.result === "REJECT");
  // 진행 중인 공정이 있으면 그것을, 아직 시작 전이면 다음 공정을 보여 준다.
  const step = scanned?.plan?.running ?? scanned?.plan?.next;
  const tasks = (scanned?.plan?.tasks ?? []).filter(
    (t) => t.entryKind === chosen?.kind,
  );

  function reset() {
    setScanned(undefined);
    setValues({});
    setLines({});
    setPicked(undefined);
    setFocus(undefined);
    setSecond({});
  }

  /** 보조 스캔(자재 LOT·박스). 찍은 자리에서 **오투입을 바로 말해 준다**(F14·F31). */
  async function look(name: string) {
    const barcode = (values[name] ?? "").trim();
    if (!barcode || !chosen) return;
    const body = await send<ScanResult>("/scans", "POST", {
      terminalCode: terminal,
      barcode,
      entryKinds: [chosen.kind],
      primary: false,
    });
    if (body) setSecond((p) => ({ ...p, [name]: body }));
  }

  async function scan(barcode: string) {
    const body = await send<ScanResult>("/scans", "POST", {
      terminalCode: terminal,
      barcode,
      entryKinds: spec.kinds.map((k) => k.kind),
    });
    if (!body) return;
    reset();
    setScanned(body);
    setCode("");
    setDone(undefined);
    // 완료 화면은 투입 수량을 미리 채운다 — 현장이 수량을 맞히게 하지 않는다.
    const input = body.plan?.running?.inputQty;
    if (input) setValues({ goodQty: String(Number(input)), defectQty: "0" });
    // 창고: 이 바코드가 걸린 지시가 하나뿐이면 현장이 고를 것이 없다. 번호와 수량을 채운다.
    const open = (body.plan?.tasks ?? []).filter((t) =>
      spec.kinds.some((k) => k.kind === t.entryKind),
    );
    if (open.length > 0 && open.every((t) => t.docNo === open[0].docNo))
      setValues((p) => ({
        ...p,
        docNo: open[0].docNo,
        ...(open[0].qty ? { qty: String(Number(open[0].qty)) } : {}),
      }));
  }

  function built(): { code: string; value?: string; passValue?: boolean }[] {
    if (chosen?.extras.some((e) => e.kind === "defects"))
      return Object.entries(lines)
        .filter(([, value]) => Number(value) > 0)
        .map(([key, value]) => ({ code: key, value }));
    if (chosen?.extras.some((e) => e.kind === "count"))
      return tasks
        .filter((t) => (lines[String(t.lineId)] ?? "") !== "")
        .map((t) => ({
          code: String(t.lineId),
          value: lines[String(t.lineId)],
        }));
    if (chosen?.extras.some((e) => e.kind === "inspect"))
      return items
        .filter(
          (item) => lines[item.seq] !== undefined && lines[item.seq] !== "",
        )
        .map((item) =>
          item.method === "PASS_FAIL"
            ? { code: String(item.seq), passValue: lines[item.seq] === "PASS" }
            : { code: String(item.seq), value: lines[item.seq] },
        );
    return [];
  }

  async function confirm() {
    if (!scanned || !chosen) return;
    const body = await send<Entry>("/entries", "POST", {
      terminalCode: terminal,
      entryKind: chosen.kind,
      [spec.primary]: scanned.code,
      ...values,
      lines: built(),
    });
    if (!body) return;
    reset();
    setDone(`${entryLabel(spec.mode, body.entryKind)} 확정 — ${body.entryNo}`);
  }

  function key(name: string, press: string) {
    const write = (previous: Record<string, string>) => ({
      ...previous,
      [name]:
        press === "←"
          ? (previous[name] ?? "").slice(0, -1)
          : (previous[name] ?? "") + press,
    });
    if (name.startsWith("line:")) setLines((p) => write(p));
    else setValues((p) => write(p));
  }

  function field(name: string, label: string, store: "values" | "lines") {
    const bag = store === "values" ? values : lines;
    const set = store === "values" ? setValues : setLines;
    const id = store === "values" ? name : `line:${name}`;
    return (
      <label className="pop-field" key={id}>
        <span>{label}</span>
        <input
          inputMode="decimal"
          value={bag[name] ?? ""}
          onFocus={() => setFocus(id)}
          onChange={(e) => set((p) => ({ ...p, [name]: e.target.value }))}
        />
      </label>
    );
  }

  function extra(item: Extra) {
    if (item.kind === "qty") return field(item.name, item.label, "values");
    if (item.kind === "scan") {
      const answer = second[item.name];
      return (
        <div key={item.name}>
          <label className="pop-field">
            <span>{item.label}</span>
            <input
              value={values[item.name] ?? ""}
              autoComplete="off"
              onChange={(e) =>
                setValues((p) => ({
                  ...p,
                  [item.name]: e.target.value.toUpperCase(),
                }))
              }
              onKeyDown={(e) => {
                // 스캐너는 글자를 넣고 Enter를 친다. 보조 스캔도 **원장에 남긴다**(F41).
                if (e.key !== "Enter") return;
                e.preventDefault();
                void look(item.name);
              }}
            />
            <button
              type="button"
              className="secondary"
              disabled={pending || !values[item.name]}
              onClick={() => void look(item.name)}
            >
              확인
            </button>
          </label>
          {answer && (
            <p
              className={
                answer.result === "OK" ? "pop-note" : "pop-note pop-reject"
              }
              role={answer.result === "OK" ? "status" : "alert"}
            >
              {answer.result === "OK" ? answer.label : answer.message}
            </p>
          )}
        </div>
      );
    }
    if (item.kind === "pick") {
      const list =
        item.from === "timing"
          ? TIMING
          : item.from === "shortage"
            ? SHORTAGE
            : codes[item.from];
      return (
        <div
          className="pop-pick"
          key={item.name}
          role="group"
          aria-label={item.label}
        >
          <span>{item.label}</span>
          {list.length === 0 && <p className="muted">고를 코드가 없습니다.</p>}
          {list.map((one) => (
            <button
              key={one.code}
              type="button"
              className={
                values[item.name] === one.code ? "pop-big" : "secondary pop-big"
              }
              onClick={() =>
                setValues((p) => ({ ...p, [item.name]: one.code }))
              }
            >
              {one.name}
            </button>
          ))}
        </div>
      );
    }
    if (item.kind === "task") {
      if (tasks.length === 0)
        return (
          <p className="muted" key="task">
            지금 이 바코드로 할 열린 지시가 없습니다.
          </p>
        );
      const where = (one: Task) =>
        [
          one.docNo,
          one.itemName,
          one.fromLocation ?? one.toLocation,
          one.qty ? `${qty(one.qty)} ${one.unit}` : null,
        ]
          .filter(Boolean)
          .join(" · ");
      if (tasks.length === 1)
        return (
          <p className="pop-note" key="task">
            {item.label} {where(tasks[0])}
          </p>
        );
      return (
        <div
          className="pop-pick"
          key="task"
          role="group"
          aria-label={item.label}
        >
          <span>{item.label}</span>
          {tasks.map((one) => (
            <button
              key={`${one.docNo}:${one.lineNo}`}
              type="button"
              className={
                values.docNo === one.docNo ? "pop-big" : "secondary pop-big"
              }
              onClick={() =>
                setValues((p) => ({
                  ...p,
                  docNo: one.docNo,
                  ...(one.qty ? { qty: String(Number(one.qty)) } : {}),
                }))
              }
            >
              {where(one)}
            </button>
          ))}
        </div>
      );
    }
    if (item.kind === "count")
      return (
        <div className="pop-lines" key="count">
          <span>센 수량</span>
          {tasks.length === 0 && (
            <p className="muted">이 위치에서 셀 실사 줄이 없습니다.</p>
          )}
          {tasks.map((one) =>
            field(
              String(one.lineId),
              `${one.itemName}${one.lotNo ? ` · ${one.lotNo}` : ""} (${one.unit})`,
              "lines",
            ),
          )}
        </div>
      );
    if (item.kind === "defects")
      return (
        <div className="pop-lines" key="defects">
          <span>불량 코드별 수량</span>
          {codes.defectCodes.length === 0 && (
            <p className="muted">등록된 불량 코드가 없습니다.</p>
          )}
          {codes.defectCodes.map((one) =>
            field(one.code, `${one.code} ${one.name}`, "lines"),
          )}
        </div>
      );
    return (
      <div className="pop-lines" key="inspect">
        <span>검사 값</span>
        {items.length === 0 && (
          <p className="muted">
            이 공정에 등록된 검사 항목이 없습니다(MES 공정 검사 기준).
          </p>
        )}
        {items.map((one) =>
          one.method === "PASS_FAIL" ? (
            <div
              className="pop-pick"
              key={one.seq}
              role="group"
              aria-label={one.name}
            >
              <span>{one.name}</span>
              {["PASS", "FAIL"].map((verdict) => (
                <button
                  key={verdict}
                  type="button"
                  className={
                    lines[one.seq] === verdict ? "pop-big" : "secondary pop-big"
                  }
                  onClick={() =>
                    setLines((p) => ({ ...p, [one.seq]: verdict }))
                  }
                >
                  {verdict === "PASS" ? "합격" : "불합격"}
                </button>
              ))}
            </div>
          ) : (
            field(
              String(one.seq),
              `${one.name} (${limit(one.lowerLimit)}~${limit(one.upperLimit)} ${one.unit ?? ""})`,
              "lines",
            )
          ),
        )}
      </div>
    );
  }

  return (
    <div className="page-fill">
      <PageTitle
        id={spec.id}
        title={spec.title}
        help={`pop/${spec.id.toLowerCase()}`}
        actions={
          <label>
            단말
            <select
              value={terminal}
              onChange={(e) => {
                setTerminal(e.target.value);
                reset();
                setDone(undefined);
              }}
            >
              {terminals.map((t) => (
                <option key={t.code} value={t.code}>
                  {t.code} {t.name}
                </option>
              ))}
            </select>
          </label>
        }
      />
      <ErrorNotice error={error} retry={reload} />
      <ErrorNotice error={saveError} />
      {!data ? (
        <Loading />
      ) : !here ? (
        <p className="notice">
          사용 중인 {spec.mode === "PRODUCTION" ? "생산" : "창고"} 단말이
          없습니다. 단말·작업자 관리(T-20)에서 먼저 등록하세요.
        </p>
      ) : !session ? (
        <p className="notice">
          먼저 시작·교대(T-01)에서 작업자 바코드를 찍으세요. 누가 넣었는지
          모르는 기록은 남기지 않습니다.
        </p>
      ) : (
        <Shell
          title={spec.title}
          where={`${here.name} · ${session.operatorName}`}
        >
          {done && (
            <p role="status" className="pop-note">
              {done}
            </p>
          )}
          <ScanField
            label={spec.scanLabel}
            value={code}
            onChange={setCode}
            onSubmit={(value) => void scan(value)}
            disabled={pending}
            hold={!scanned}
          />
          {scanned && scanned.result === "REJECT" && (
            <p role="alert" className="pop-empty pop-reject">
              {scanned.message}
            </p>
          )}
          {ready && scanned && (
            <div className="pop-card">
              <div className="pop-who">
                <strong>{scanned.label}</strong>
                <span className="pop-where">
                  {KIND[scanned.targetKind] ?? scanned.targetKind} ·{" "}
                  {(scanned.state && STATE[scanned.state]) ?? scanned.state}
                </span>
                {step?.inputQty && (
                  <span className="pop-since">
                    {step.processName} 투입 {qty(step.inputQty)}
                  </span>
                )}
              </div>
              {scanned.result === "WARN" && (
                <p role="alert" className="pop-note">
                  경고: {scanned.message}
                </p>
              )}
              {offered.length > 1 && (
                <div className="pop-pick" role="group" aria-label="할 일">
                  {offered.map((one) => (
                    <button
                      key={one.kind}
                      type="button"
                      className={
                        chosen?.kind === one.kind
                          ? "pop-big"
                          : "secondary pop-big"
                      }
                      onClick={() => setPicked(one.kind)}
                    >
                      {entryLabel(spec.mode, one.kind)}
                    </button>
                  ))}
                </div>
              )}
              {chosen?.extras.map(extra)}
              {focus && (
                <Keypad
                  disabled={pending}
                  onKey={(press) => key(focus.replace(/^line:/, ""), press)}
                  keys={[
                    "1",
                    "2",
                    "3",
                    "4",
                    "5",
                    "6",
                    "7",
                    "8",
                    "9",
                    ".",
                    "0",
                    "←",
                  ]}
                />
              )}
              <div className="pop-scan">
                <button
                  type="button"
                  className="pop-big"
                  disabled={pending || !chosen || blocked}
                  onClick={() => void confirm()}
                >
                  확정
                </button>
                <button
                  type="button"
                  className="secondary pop-big"
                  disabled={pending}
                  onClick={reset}
                >
                  취소
                </button>
              </div>
            </div>
          )}
          <p className="pop-note muted" role="note">
            {spec.hint}
          </p>
          {recent.length > 0 && (
            <table className="pop-recent">
              <caption>최근 입력과 반영 결과</caption>
              <tbody>
                {recent.map((one) => (
                  <tr key={one.id}>
                    <td>{clock(one.confirmedAt)}</td>
                    <td>{one.entryNo}</td>
                    <td>{entryLabel(spec.mode, one.entryKind)}</td>
                    <td>
                      <Result entry={one} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Shell>
      )}
    </div>
  );
}
