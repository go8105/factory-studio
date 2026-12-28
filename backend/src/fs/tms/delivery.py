"""배송 실행 — 기사 화면 (DSN-23 F22~F25, 화면 R-06·R-07).

기사는 **기사 코드 하나로 자기 배송을 찾는다**(Q4). 단말에 로그인이 없는 현장 화면이라
POP의 K 패턴을 그대로 쓴다 — 코드를 넣으면 그 사람의 운행이 나온다.

- 방문은 **도착한 뒤에** 끝난다(PENDING→LOADED→ARRIVED→DELIVERED/PARTIAL/FAILED).
  도착 시각은 F22가 필수로 둔 값이라 건너뛰지 않는다.
- **인수에는 받은 사람 이름이, 실패에는 사유가 있어야 한다.** 부분 인수는 메모까지 —
  무엇이 덜 갔는지 적지 않으면 ERP가 반품을 만들 근거가 없다(F24).
- 갈 곳이 더 없으면 **운행이 저절로 완료**되고, 그 자리에서 운임 줄이 생긴다(F31). 상차가 다
  끝나면 배차가 LOADED가 되는 것과 같다 — 기사에게 단추를 하나 더 누르게 하지 않는다.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.engine import action, read
from fs.common.master import present
from fs.common.scope import read_scope
from fs.tms import cost
from fs.tms.dispatch import _DISPATCH_SQL, _STOPS_SQL, _header, _now, _present
from fs.tms.service import _S, MODULE, _conflict, _invalid, _missing, _row, _scope

# 아직 갈 곳. 하나도 남지 않으면 운행이 끝난다.
_LEFT = "s.status IN ('PENDING', 'LOADED', 'ARRIVED')"

FAIL_REASONS = ("ABSENT", "REFUSED", "DAMAGED", "OTHER")


def my_dispatches(context: AuthContext, driver_code: str) -> list[dict[str, Any]]:
    """R-06 내 배송. 상차를 마친 운행만 — 계획 중인 배차는 아직 기사의 일이 아니다."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        rows = connection.execute(
            text(
                _DISPATCH_SQL
                + " AND r.code=:code AND d.status IN ('LOADED','DEPARTED','COMPLETED')"
                " ORDER BY d.dispatch_on DESC, d.dispatch_no LIMIT 10"
            ),
            {**_scope(scoped), "code": driver_code},
        ).mappings()
        out = []
        for row in rows:
            data = _present(dict(row))
            stops = connection.execute(
                text(_STOPS_SQL), {**_scope(scoped), "d": row["id"]}
            ).mappings()
            data["stops"] = [present(dict(s)) for s in stops]
            out.append(data)
        return out


def _stop(
    connection: Connection, scoped: AuthContext, dispatch_id: int, seq: int
) -> dict[str, Any]:
    found = _row(
        connection,
        scoped,
        f"SELECT * FROM tms.dispatch_stop WHERE {_S} AND dispatch_id=:d AND seq=:seq",
        d=dispatch_id,
        seq=seq,
    )
    if found is None:
        raise _missing("방문을 찾을 수 없습니다.")
    return found


def _departed(head: dict[str, Any]) -> None:
    if head["status"] != "DEPARTED":
        raise _conflict("출발한 배차에서만 배송을 기록합니다.", "DISPATCH_NOT_DEPARTED")


def arrive(context: AuthContext, no: str, seq: int, key: str) -> dict[str, Any]:
    """R-07 도착. 실어 둔 방문에만 찍는다 — 싣지 않은 짐은 내릴 것이 없다."""

    def run(connection: Connection, scoped: AuthContext):
        head = _header(connection, scoped, no)
        _departed(head)
        stop = _stop(connection, scoped, head["id"], seq)
        if stop["status"] != "LOADED":
            raise _conflict("상차한 방문만 도착할 수 있습니다.", "STOP_NOT_LOADED")
        connection.execute(
            text(
                f"UPDATE tms.dispatch_stop SET status='ARRIVED', arrived_at=:at "
                f"WHERE {_S} AND id=:id"
            ),
            {**_scope(scoped), "id": stop["id"], "at": _now()},
        )
        return _present(_header(connection, scoped, no)), "dispatch", head["id"]

    return action(MODULE, context, "tms.stop.arrive", key, {"no": no, "seq": seq}, run)


def _checked(values: dict[str, Any]) -> tuple[str | None, str | None, str | None]:
    """인수·실패 입력을 맞춰 본다. DB CHECK와 같은 규칙을 먼저 사람 말로 돌려준다."""
    result = values["result"]
    receiver = (values.get("receiver_name") or "").strip() or None
    reason = values.get("fail_reason")
    note = (values.get("note") or "").strip() or None
    if result == "FAILED":
        if reason not in FAIL_REASONS:
            raise _invalid("fail_reason", "실패 사유를 고르세요.")
        if receiver:
            raise _invalid("receiver_name", "실패한 배송에는 인수자가 없습니다.")
        return None, reason, note
    if reason is not None:
        raise _invalid("fail_reason", "인수한 배송에는 실패 사유가 없습니다.")
    if not receiver:
        raise _invalid("receiver_name", "받은 사람 이름을 적으세요.")
    if result == "PARTIAL" and not note:
        # 무엇이 덜 갔는지 없으면 ERP가 반품을 만들 근거가 없다(F24).
        raise _invalid("note", "덜 간 것이 무엇인지 적으세요.")
    return receiver, None, note


def finish(
    context: AuthContext, no: str, seq: int, values: dict[str, Any], key: str
) -> dict[str, Any]:
    """R-07 인수·부분 인수·실패. 갈 곳이 더 없으면 그 자리에서 운행이 완료된다."""

    def run(connection: Connection, scoped: AuthContext):
        head = _header(connection, scoped, no)
        _departed(head)
        stop = _stop(connection, scoped, head["id"], seq)
        if stop["status"] != "ARRIVED":
            raise _conflict("도착을 찍은 방문만 끝낼 수 있습니다.", "STOP_NOT_ARRIVED")
        receiver, reason, note = _checked(values)
        now = _now()
        connection.execute(
            text(
                f"UPDATE tms.dispatch_stop SET status=:status, finished_at=:at, "
                f" receiver_name=:receiver, fail_reason=:reason, note=:note "
                f"WHERE {_S} AND id=:id"
            ),
            {
                **_scope(scoped),
                "id": stop["id"],
                "status": values["result"],
                "at": now,
                "receiver": receiver,
                "reason": reason,
                "note": note,
            },
        )
        left = connection.execute(
            text(
                f"SELECT count(*) FROM tms.dispatch_stop s WHERE s.workspace_id=:w "
                f"AND s.generation_id=:g AND s.dispatch_id=:d AND {_LEFT}"
            ),
            {**_scope(scoped), "d": head["id"]},
        ).scalar_one()
        if not left:
            connection.execute(
                text(
                    f"UPDATE tms.dispatch SET status='COMPLETED', completed_at=:at "
                    f"WHERE {_S} AND id=:id"
                ),
                {**_scope(scoped), "id": head["id"], "at": now},
            )
            # 운임은 운행이 끝난 자리에서 생긴다(F31). 운임표가 없으면 아무 줄도 안 만든다.
            cost.make_freight(connection, scoped, head["id"])
        return _present(_header(connection, scoped, no)), "dispatch", head["id"]

    return action(
        MODULE,
        context,
        "tms.stop.finish",
        key,
        {"no": no, "seq": seq, **values},
        run,
    )
