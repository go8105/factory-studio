"""POP-1a 모듈 행 — 이미 있는 공간에 pop 모듈을 켠다.

새로 만드는 공간은 시드(`create_template`)가 `MODULE_KEYS`대로 모듈 행을 만든다. 하지만
**이미 있는 공간**(운영 회원 공간·살아 있는 게스트 공간)에는 행이 없어 `module_available`이
거짓을 돌려주고 POP가 '꺼짐'으로 보인다. 그 행을 여기서 채운다(본보기 `w1a_hr_module`).

되돌리기는 행을 지운다 — **`pop1`이 옛 CHECK를 되살리기 전에** 지워야 한다(알렘빅이 이 revision을
먼저 되돌리므로 순서가 맞다). 평가도 함께 지운다: POP가 사라지는 되돌리기에서 POP 평가만 남으면
CHECK 복원이 막힌다.
"""

from alembic import op

revision = "pop1_module"
down_revision = "pop1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO core.workspace_module (workspace_id, module_key, enabled)
        SELECT w.id, 'pop', true FROM core.workspace w
        WHERE NOT EXISTS (
          SELECT 1 FROM core.workspace_module m
          WHERE m.workspace_id = w.id AND m.module_key = 'pop'
        )
        """
    )


def downgrade() -> None:
    op.execute("DELETE FROM core.app_review WHERE module_key = 'pop'")
    op.execute("DELETE FROM core.workspace_module WHERE module_key = 'pop'")
