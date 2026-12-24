"""POP 스캔 원장과 확정 입력 (DSN-22 F31·F41·F42, 화면 T-03~T-09).

현장의 한 동작은 **스캔 → 확인 → 확정** 세 걸음이다.

- **스캔**은 모든 시도를 원장에 남긴다(F41). 거부된 스캔도 남는다 — 왜 못 했는지가 현장의 질문이다.
- **확인**은 MES·WMS의 `pop_context` 읽기다. 바코드가 무엇이고 지금 무엇을 할 수 있는지는
  그쪽이 안다. POP는 그 답을 스냅샷으로 적어 둘 뿐 자기 판단을 만들지 않는다.
- **확정**은 같은 확인을 한 번 더 하고 `pop.entry`에 적는다. 적은 뒤에는 **바꾸지 않는다** —
  정정은 CANCEL 입력이고 다시 하려면 새 입력이다(F44).

**POP는 mes·wms 스키마에 쓰지 않는다.** 가져가는 것은 그쪽 몫이다(`fs.mes.pop_import`).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.engine import action, read
from fs.common.errors import ApiError
from fs.common.master import present
from fs.common.scope import read_scope
from fs.mes import interface as mes
from fs.pop.service import MODULE, _invalid, _row, _scope
from fs.wms import interface as wms

_S = "workspace_id=:w AND generation_id=:g"
# 단말 모드가 곧 어느 솔루션으로 갈 입력인지를 정한다.
SOLUTION = {"PRODUCTION": "MES", "WAREHOUSE": "WMS"}
# 입력을 **결정하는** 스캔 값이 들어가는 칸. 확정 전에 이 값을 다시 확인한다.
# 솔루션마다 따로 적는다 — RECEIVE·ISSUE는 생산과 창고에서 **뜻이 다르다**.
PRIMARY = {
    "MES": {
        "ARRIVE": "lot_no",
        "START": "lot_no",
        "COMPLETE": "lot_no",
        "ISSUE": "lot_no",
        "PACK": "lot_no",
        "RECEIVE": "packing_no",
        "DOWNTIME": "equipment_code",
        "INSPECT": "lot_no",
    },
    "WMS": {
        "RECEIVE": "item_code",
        "PUTAWAY": "lot_no",
        "PICK": "lot_no",
        "ISSUE": "lot_no",
        "COUNT": "location_code",
        "MOVE": "lot_no",
    },
}
# 그 입력이 없으면 가져가는 쪽이 아무것도 못 하는 칸들.
REQUIRED = {
    "MES": {
        "ARRIVE": ("lot_no",),
        "START": ("lot_no", "equipment_code"),
        "COMPLETE": ("lot_no", "good_qty", "defect_qty"),
        # ISSUE의 barcode_value는 **자재 LOT**이다 — 이 입력을 결정하는 두 번째 스캔(F14).
        "ISSUE": ("lot_no", "barcode_value", "qty"),
        "PACK": ("lot_no", "packing_no", "qty"),
        "RECEIVE": ("packing_no",),
        "DOWNTIME": ("equipment_code", "reason_code"),
        # INSPECT의 reason_code는 검사 시점(FIRST·MIDDLE·LAST)이다. 둘 다 "왜/언제"를 가리키는
        # 한 칸짜리 코드라 같은 칸을 쓴다 — 시점만을 위한 칸을 따로 두지 않았다.
        "INSPECT": ("lot_no", "reason_code"),
    },
    "WMS": {
        "RECEIVE": ("item_code", "doc_no", "qty"),
        "PUTAWAY": ("lot_no", "to_location_code"),
        "PICK": ("lot_no", "doc_no", "qty", "to_location_code"),
        "ISSUE": ("lot_no", "doc_no", "qty"),
        "COUNT": ("location_code", "doc_no"),
        "MOVE": ("lot_no", "location_code", "to_location_code", "qty"),
    },
}
LINE_KIND = {
    "MES": {"COMPLETE": "DEFECT", "INSPECT": "INSPECT"},
    "WMS": {"COUNT": "COUNT"},
}
KIND_LABEL = {
    "MES": {
        "ARRIVE": "공정 입고",
        "START": "작업 시작",
        "COMPLETE": "작업 완료",
        "ISSUE": "자재 투입",
        "PACK": "패킹",
        "RECEIVE": "완제품 입고",
        "DOWNTIME": "비가동",
        "INSPECT": "공정 검사",
    },
    "WMS": {
        "RECEIVE": "입고 검수",
        "PUTAWAY": "적치",
        "PICK": "피킹",
        "ISSUE": "생산 불출",
        "COUNT": "실사",
        "MOVE": "위치 이동",
    },
}
VALUE_COLUMNS = (
    "barcode_value",
    "lot_no",
    "work_order_no",
    "equipment_code",
    "item_code",
    "location_code",
    "to_location_code",
    "packing_no",
    "doc_no",
    "qty",
    "good_qty",
    "defect_qty",
    "unit",
    "reason_code",
    "note",
)

ENTRY_SQL = """
SELECT e.id, e.entry_no, e.target_solution, e.entry_kind, e.confirmed_at,
       e.operator_code, e.terminal_code, e.barcode_value, e.lot_no, e.equipment_code,
       e.item_code, e.location_code, e.to_location_code, e.packing_no, e.doc_no,
       e.qty, e.good_qty, e.defect_qty, e.unit, e.reason_code, e.note
FROM pop.entry e
WHERE e.workspace_id=:w AND e.generation_id=:g
"""


def _open_session(connection: Connection, scoped: AuthContext, terminal_code: str):
    """그 단말에 서 있는 사람. 아무도 없으면 입력을 받지 않는다 — 누가 했는지 모르는 기록은 쓸모가 없다."""
    terminal = _row(connection, scoped, "terminal", terminal_code)
    if terminal is None or not terminal["is_active"]:
        raise _invalid("terminalCode", "사용 중인 단말이 아닙니다.")
    found = (
        connection.execute(
            text(
                "SELECT s.id, o.code operator_code FROM pop.session s "
                "JOIN pop.operator o ON o.workspace_id=s.workspace_id "
                "AND o.generation_id=s.generation_id AND o.id=s.operator_id "
                "WHERE s.workspace_id=:w AND s.generation_id=:g "
                "AND s.terminal_id=:t AND s.ended_at IS NULL"
            ),
            {**_scope(scoped), "t": terminal["id"]},
        )
        .mappings()
        .first()
    )
    if found is None:
        raise ApiError(
            409,
            "PRECONDITION_NOT_MET",
            "먼저 작업자 바코드를 찍으세요.",
            {"reason": "NO_SESSION"},
        )
    return terminal, found


def _look(
    connection: Connection, scoped: AuthContext, mode: str, barcode: str
) -> dict[str, Any] | None:
    """바코드가 무엇인지 묻는다. 생산 단말은 MES에, 창고 단말은 WMS에 묻는다."""
    provider = mes if mode == "PRODUCTION" else wms
    return provider.pop_context(connection, scoped, barcode)


def _judge(
    found: dict[str, Any] | None,
    entry_kinds: list[str],
    primary: bool,
    solution: str,
) -> tuple[str, str, str | None]:
    """(대상 종류, 결과, 안내). 거부 사유를 여기 한 곳에서만 만든다."""
    if found is None:
        return (
            "UNKNOWN",
            "REJECT",
            "반영할 솔루션을 사용하지 않아 입력을 받을 수 없습니다.",
        )
    if not found["found"]:
        return "UNKNOWN", "REJECT", "등록되지 않은 바코드입니다."
    kind = found["kind"]
    if primary and not set(entry_kinds) & set(found["allowed"]):
        labels = KIND_LABEL[solution]
        what = "·".join(labels.get(k, k) for k in entry_kinds)
        return kind, "REJECT", f"{found['label']}은(는) 지금 {what}할 수 없습니다."
    if found.get("warning"):
        return kind, "WARN", found["warning"]
    return kind, "OK", None


def _plan(connection: Connection, scoped: AuthContext, mode: str, found) -> Any:
    """현장이 수량과 번호를 맞히지 않게, 스캔과 함께 **다음에 할 일**을 준다.

    생산은 LOT 하나로 다음 공정·투입 수량·검사 항목이 정해지고, 창고는 그 바코드가 걸린
    열린 지시(적치·피킹·불출·검수·실사)의 줄이 그것이다.
    """
    if found is None or not found.get("found"):
        return None
    if mode == "PRODUCTION":
        if found["kind"] != "LOT":
            return None
        return mes.pop_plan(connection, scoped, found["code"])
    return wms.pop_plan(connection, scoped, found["kind"], found["code"])


def scan(context: AuthContext, values: dict[str, Any], key: str):
    """스캔 한 번. 결과가 무엇이든 원장에 남긴다(F41)."""

    def run(connection: Connection, scoped: AuthContext):
        terminal, session = _open_session(connection, scoped, values["terminal_code"])
        barcode = values["barcode"]
        primary = values.get("primary", True)
        found = _look(connection, scoped, terminal["mode"], barcode)
        kind, result, message = _judge(
            found, values["entry_kinds"], primary, SOLUTION[terminal["mode"]]
        )
        scan_id = connection.execute(
            text(
                "INSERT INTO pop.scan (workspace_id, generation_id, session_id, "
                "scanned_at, barcode_value, target_kind, result, message) "
                "VALUES (:w, :g, :s, clock_timestamp(), :code, :kind, :result, :message) "
                "RETURNING id"
            ),
            {
                **_scope(scoped),
                "s": session["id"],
                "code": barcode,
                "kind": kind,
                "result": result,
                "message": message,
            },
        ).scalar_one()
        body = {
            "barcode": barcode,
            "targetKind": kind,
            "result": result,
            "message": message,
            "code": None if found is None else found["code"],
            "label": None if found is None else found["label"],
            "state": None if found is None else found["state"],
            "allowed": [] if found is None else found["allowed"],
            "plan": _plan(connection, scoped, terminal["mode"], found),
        }
        return body, "scan", scan_id

    return action(MODULE, context, "pop.scan.create", key, values, run, 201)


def _lines(
    solution: str, entry_kind: str, lines: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    kind = LINE_KIND[solution].get(entry_kind)
    if lines and kind is None:
        raise _invalid("lines", "이 입력에는 명세를 붙이지 않습니다.")
    return [{**line, "line_kind": kind} for line in lines]


def confirm(context: AuthContext, values: dict[str, Any], key: str):
    """확정. 한 번 더 확인하고 적은 뒤에는 바꾸지 않는다 — 정정은 CANCEL 입력이다."""

    def run(connection: Connection, scoped: AuthContext):
        terminal, session = _open_session(connection, scoped, values["terminal_code"])
        entry_kind = values["entry_kind"]
        solution = SOLUTION[terminal["mode"]]
        if entry_kind not in PRIMARY[solution]:
            raise _invalid("entryKind", "이 단말에서 할 수 있는 입력이 아닙니다.")
        for name in REQUIRED[solution][entry_kind]:
            if values.get(name) in (None, ""):
                raise _invalid(name, "이 입력에는 필요한 값입니다.")
        primary_value = values[PRIMARY[solution][entry_kind]]
        found = _look(connection, scoped, terminal["mode"], primary_value)
        _, result, message = _judge(found, [entry_kind], True, solution)
        if result == "REJECT":
            raise ApiError(
                409, "PRECONDITION_NOT_MET", message, {"reason": "SCAN_REJECTED"}
            )
        lines = _lines(solution, entry_kind, values.get("lines") or [])
        entry_no = connection.execute(
            text(
                "WITH s AS (SELECT 'PE-' || to_char(clock_timestamp() AT TIME ZONE "
                "'Asia/Seoul', 'YYYYMMDD') || '-' stem) "
                "SELECT s.stem || lpad(CAST(count(e.id) + 1 AS text), 4, '0') FROM s "
                "LEFT JOIN pop.entry e ON e.workspace_id=:w AND e.generation_id=:g "
                "AND e.entry_no LIKE s.stem || '%' "
                "GROUP BY s.stem"
            ),
            _scope(scoped),
        ).scalar_one()
        columns = [c for c in VALUE_COLUMNS if values.get(c) is not None]
        entry_id = connection.execute(
            text(
                "INSERT INTO pop.entry (workspace_id, generation_id, entry_no, session_id, "
                "operator_code, terminal_code, target_solution, entry_kind, confirmed_at"
                + "".join(f", {c}" for c in columns)
                + ") VALUES (:w, :g, :no, :s, :operator, :terminal, :solution, :kind, "
                "clock_timestamp()"
                + "".join(f", :{c}" for c in columns)
                + ") RETURNING id"
            ),
            {
                **_scope(scoped),
                "no": entry_no,
                "s": session["id"],
                "operator": session["operator_code"],
                "terminal": terminal["code"],
                "solution": solution,
                "kind": entry_kind,
                **{c: values[c] for c in columns},
            },
        ).scalar_one()
        for number, line in enumerate(lines, start=1):
            connection.execute(
                text(
                    "INSERT INTO pop.entry_line (workspace_id, generation_id, entry_id, "
                    "line_no, line_kind, code, value, pass_value) "
                    "VALUES (:w, :g, :e, :no, :kind, :code, :value, :pass)"
                ),
                {
                    **_scope(scoped),
                    "e": entry_id,
                    "no": number,
                    "kind": line["line_kind"],
                    "code": line["code"],
                    "value": line.get("value"),
                    "pass": line.get("pass_value"),
                },
            )
        body = _entry(connection, scoped, entry_id)
        body["scanResult"] = result
        body["scanMessage"] = message
        return body, "entry", entry_id

    return action(MODULE, context, "pop.entry.confirm", key, values, run, 201)


def _entry(connection: Connection, scoped: AuthContext, entry_id: int):
    row = (
        connection.execute(
            text(ENTRY_SQL + " AND e.id=:id"), {**_scope(scoped), "id": entry_id}
        )
        .mappings()
        .one()
    )
    return present(row)


def recent(
    context: AuthContext, terminal_code: str, limit: int = 10
) -> list[dict[str, Any]]:
    """그 단말의 최근 확정 입력과 **반영 결과**(F43). 목록에 없는 번호는 아직 대기다."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        rows = [
            present(r)
            for r in connection.execute(
                text(
                    ENTRY_SQL
                    + " AND e.terminal_code=:code ORDER BY e.confirmed_at DESC, e.id DESC"
                    " LIMIT :limit"
                ),
                {**_scope(scoped), "code": terminal_code, "limit": limit},
            ).mappings()
        ]
        for solution, provider in (("MES", mes), ("WMS", wms)):
            numbers = [r["entryNo"] for r in rows if r["targetSolution"] == solution]
            results = provider.pop_results(connection, scoped, numbers) or {}
            for row in rows:
                if row["targetSolution"] == solution:
                    row["importResult"] = results.get(row["entryNo"])
        return rows


def lookups(context: AuthContext, terminal_code: str) -> dict[str, Any]:
    """단말이 고를 코드 목록. 바코드가 없는 값(불량·사유)은 큰 버튼으로 고른다."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        terminal = _row(connection, scoped, "terminal", terminal_code)
        if terminal is None:
            raise ApiError(404, "NOT_FOUND", "단말을 찾을 수 없습니다.")
        if terminal["mode"] != "PRODUCTION":
            return {"equipments": [], "defectCodes": [], "reasonCodes": []}
        codes = mes.pop_codes(connection, scoped)
        return codes or {"equipments": [], "defectCodes": [], "reasonCodes": []}
