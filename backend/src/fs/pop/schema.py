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
