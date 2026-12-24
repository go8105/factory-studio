"""POP 요청 본문 (DSN-22). 코드는 곧 바코드라 모양을 DB CHECK와 같게 받는다."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Code = Annotated[str, Field(pattern=r"^[A-Z0-9][A-Z0-9_-]{0,29}$")]
TerminalKind = Literal["KIOSK", "TABLET", "HANDY"]
TerminalMode = Literal["PRODUCTION", "WAREHOUSE"]
OperatorRole = Literal["PRODUCTION", "WAREHOUSE", "BOTH"]


class ApiModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", populate_by_name=True, str_strip_whitespace=True
    )


class TerminalCreate(ApiModel):
    code: Code
    name: str = Field(min_length=1, max_length=100)
    kind: TerminalKind = "KIOSK"
    mode: TerminalMode = "PRODUCTION"
    # 설치 위치는 MES 공정 코드나 WMS 위치 코드의 **스냅샷**이다(FK가 아니다).
    location_code: str = Field(alias="locationCode", min_length=1, max_length=40)
    is_active: bool = Field(True, alias="isActive")


class TerminalUpdate(ApiModel):
    name: str | None = Field(None, min_length=1, max_length=100)
    kind: TerminalKind | None = None
    mode: TerminalMode | None = None
    location_code: str | None = Field(
        None, alias="locationCode", min_length=1, max_length=40
    )
    is_active: bool | None = Field(None, alias="isActive")


class OperatorCreate(ApiModel):
    code: Code
    name: str = Field(min_length=1, max_length=100)
    role: OperatorRole = "PRODUCTION"
    hr_employee_code: str | None = Field(
        None, alias="hrEmployeeCode", min_length=1, max_length=30
    )
    is_active: bool = Field(True, alias="isActive")


class OperatorUpdate(ApiModel):
    name: str | None = Field(None, min_length=1, max_length=100)
    role: OperatorRole | None = None
    hr_employee_code: str | None = Field(
        None, alias="hrEmployeeCode", min_length=1, max_length=30
    )
    is_active: bool | None = Field(None, alias="isActive")


class SessionStart(ApiModel):
    terminal_code: Code = Field(alias="terminalCode")
    # 스캐너가 넣는 작업자 바코드. 사람이 손으로 칠 수도 있어 앞뒤 공백을 떤다.
    operator_code: Code = Field(alias="operatorCode")


# 생산 여덟 + 창고 여섯. **RECEIVE·ISSUE는 이름만 같다** — 생산에서는 완제품 입고·자재
# 투입이고 창고에서는 입고 검수·생산 불출이다. 단말 모드가 어느 쪽인지 정한다.
EntryKind = Literal[
    "ARRIVE",
    "START",
    "COMPLETE",
    "ISSUE",
    "PACK",
    "RECEIVE",
    "DOWNTIME",
    "INSPECT",
    "PUTAWAY",
    "PICK",
    "COUNT",
    "MOVE",
]
QTY = r"^\d{1,15}(\.\d{1,3})?$"  # numeric(18,3)
Barcode = Annotated[str, Field(min_length=1, max_length=80)]


class ScanRequest(ApiModel):
    terminal_code: Code = Field(alias="terminalCode")
    barcode: Barcode
    # 이 화면이 할 수 있는 동작들. 한 화면이 둘을 하기도 한다(T-04 시작·완료).
    entry_kinds: list[EntryKind] = Field(alias="entryKinds", min_length=1, max_length=4)
    # 이 스캔이 입력을 **결정하는** 값인지. 보조 스캔(자재 LOT·박스)은 찾기만 하면 된다.
    primary: bool = True


class EntryLine(ApiModel):
    code: str = Field(min_length=1, max_length=50)
    value: str | None = Field(None, pattern=QTY)
    pass_value: bool | None = Field(None, alias="passValue")


class EntryCreate(ApiModel):
    terminal_code: Code = Field(alias="terminalCode")
    entry_kind: EntryKind = Field(alias="entryKind")
    barcode_value: Barcode | None = Field(None, alias="barcodeValue")
    lot_no: str | None = Field(None, alias="lotNo", max_length=50)
    equipment_code: str | None = Field(None, alias="equipmentCode", max_length=40)
    item_code: str | None = Field(None, alias="itemCode", max_length=40)
    location_code: str | None = Field(None, alias="locationCode", max_length=40)
    to_location_code: str | None = Field(None, alias="toLocationCode", max_length=40)
    packing_no: str | None = Field(None, alias="packingNo", max_length=40)
    # 창고 입력이 따라가는 지시 번호(입고 예정·피킹·불출·실사).
    doc_no: str | None = Field(None, alias="docNo", max_length=40)
    qty: str | None = Field(None, pattern=QTY)
    good_qty: str | None = Field(None, alias="goodQty", pattern=QTY)
    defect_qty: str | None = Field(None, alias="defectQty", pattern=QTY)
    unit: str | None = Field(None, max_length=10)
    # 비가동 사유이자 공정 검사 시점(FIRST·MIDDLE·LAST)이다.
    reason_code: str | None = Field(None, alias="reasonCode", max_length=30)
    note: str | None = Field(None, max_length=300)
    # 거부된 입력을 고쳐 다시 낼 때 가리키는 원 입력. 원 입력은 그대로 남는다(F44).
    resubmit_of_entry_no: str | None = Field(
        None, alias="resubmitOfEntryNo", max_length=40
    )
    lines: list[EntryLine] = Field(default_factory=list, max_length=50)


class EntryCancel(ApiModel):
    terminal_code: Code = Field(alias="terminalCode")
    entry_no: str = Field(alias="entryNo", min_length=1, max_length=40)
    note: str | None = Field(None, max_length=300)


CallKind = Literal["MATERIAL", "QUALITY", "MAINTENANCE", "SUPERVISOR"]


class CallRaise(ApiModel):
    terminal_code: Code = Field(alias="terminalCode")
    call_kind: CallKind = Field(alias="callKind")
    note: str | None = Field(None, max_length=300)


class CallAck(ApiModel):
    responder_name: str = Field(alias="responderName", min_length=1, max_length=60)
