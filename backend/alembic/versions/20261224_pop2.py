"""POP-1e 스캔 원장 대상 종류에 품목(ITEM).

설계 schema.json 0.37.1(POP-1e, tools/apply_pop2.py). DSN-22 §3의 대상 목록에 품목이 빠져
있었다 — 창고 입고 검수(T-10)는 품목 바코드를 찍고 WMS pop_context가 ITEM을 돌려준다.
데이터는 바꾸지 않는다(CHECK를 넓히기만 한다).
"""

from alembic import op

revision = "pop2"
down_revision = "pop1"
branch_labels = None
depends_on = None

NEW = (
    "target_kind IN ('LOT', 'BOX', 'PALLET', 'WORK_ORDER', 'WORKER', 'EQUIPMENT', "
    "'LOCATION', 'MATERIAL_LOT', 'ITEM', 'UNKNOWN') "
    "AND result IN ('OK', 'WARN', 'REJECT')"
)
OLD = (
    "target_kind IN ('LOT', 'BOX', 'PALLET', 'WORK_ORDER', 'WORKER', 'EQUIPMENT', "
    "'LOCATION', 'MATERIAL_LOT', 'UNKNOWN') "
    "AND result IN ('OK', 'WARN', 'REJECT')"
)


def _swap(expression: str) -> None:
    op.execute("ALTER TABLE pop.scan DROP CONSTRAINT c2188_check")
    op.execute(f"ALTER TABLE pop.scan ADD CONSTRAINT c2188_check CHECK ({expression})")


def upgrade() -> None:
    _swap(NEW)


def downgrade() -> None:
    # 품목 스캔이 이미 남아 있으면 옛 CHECK 복원이 실패한다. 지우지 않고 멈추는 쪽이 안전하다.
    _swap(OLD)
