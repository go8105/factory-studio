"""POP-1a 현장 단말 스키마.

설계 schema.json 0.37.0(POP-1a)에서 tools/build_migration.py로 생성했다. 실행할 때 JSON을 읽지 않는다.
c·r 번호는 schema.json의 constraints·relations 순번이다. SERVICE/DB_POLICY는 서비스가 지키는 규칙이라 DB 제약이 아니다.
Source SHA256: 533c03c1ceede37a532460cc7de20a3f9d012038446349aa376565767c4ffcff
"""

from alembic import op

revision = "pop1"
down_revision = "erp1"
branch_labels = None
depends_on = None

STATEMENTS = [
    "CREATE SCHEMA pop",
    "CREATE TABLE pop.terminal (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, code varchar(30) NOT NULL, name varchar(100) NOT NULL, kind varchar(8) NOT NULL, mode varchar(10) NOT NULL, location_code varchar(40) NOT NULL, is_active boolean DEFAULT true NOT NULL, created_at timestamptz DEFAULT now() NOT NULL)",
    "CREATE TABLE pop.operator (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, code varchar(30) NOT NULL, name varchar(100) NOT NULL, role varchar(10) NOT NULL, hr_employee_code varchar(30), is_active boolean DEFAULT true NOT NULL, created_at timestamptz DEFAULT now() NOT NULL)",
    "CREATE TABLE pop.session (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, terminal_id bigint NOT NULL, operator_id bigint NOT NULL, started_at timestamptz NOT NULL, ended_at timestamptz, created_at timestamptz DEFAULT now() NOT NULL)",
    "CREATE TABLE pop.scan (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, session_id bigint NOT NULL, scanned_at timestamptz NOT NULL, barcode_value varchar(80) NOT NULL, target_kind varchar(12) NOT NULL, result varchar(6) NOT NULL, message varchar(300), created_at timestamptz DEFAULT now() NOT NULL)",
    "CREATE TABLE pop.entry (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, entry_no varchar(40) NOT NULL, session_id bigint NOT NULL, operator_code varchar(30) NOT NULL, terminal_code varchar(30) NOT NULL, target_solution varchar(3) NOT NULL, entry_kind varchar(10) NOT NULL, confirmed_at timestamptz NOT NULL, barcode_value varchar(80), lot_no varchar(50), work_order_no varchar(40), equipment_code varchar(40), item_code varchar(40), location_code varchar(40), to_location_code varchar(40), packing_no varchar(40), doc_no varchar(40), qty numeric(18,3), good_qty numeric(18,3), defect_qty numeric(18,3), unit varchar(10), reason_code varchar(30), note varchar(300), cancels_entry_id bigint, resubmit_of_id bigint, created_at timestamptz DEFAULT now() NOT NULL)",
    "CREATE TABLE pop.entry_line (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, entry_id bigint NOT NULL, line_no integer NOT NULL, line_kind varchar(8) NOT NULL, code varchar(50) NOT NULL, value numeric(18,4), pass_value boolean, created_at timestamptz DEFAULT now() NOT NULL)",
    "CREATE TABLE pop.call (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, call_no varchar(40) NOT NULL, terminal_id bigint NOT NULL, operator_id bigint NOT NULL, call_kind varchar(12) NOT NULL, raised_at timestamptz NOT NULL, status varchar(6) DEFAULT 'OPEN' NOT NULL, acked_at timestamptz, done_at timestamptz, responder_name varchar(60), note varchar(300), created_at timestamptz DEFAULT now() NOT NULL)",
    "ALTER TABLE pop.terminal ADD CONSTRAINT c2161_pk PRIMARY KEY (id)",
    "ALTER TABLE pop.terminal ADD CONSTRAINT c2162_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE pop.operator ADD CONSTRAINT c2163_pk PRIMARY KEY (id)",
    "ALTER TABLE pop.operator ADD CONSTRAINT c2164_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE pop.session ADD CONSTRAINT c2165_pk PRIMARY KEY (id)",
    "ALTER TABLE pop.session ADD CONSTRAINT c2166_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE pop.scan ADD CONSTRAINT c2167_pk PRIMARY KEY (id)",
    "ALTER TABLE pop.scan ADD CONSTRAINT c2168_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE pop.entry ADD CONSTRAINT c2169_pk PRIMARY KEY (id)",
    "ALTER TABLE pop.entry ADD CONSTRAINT c2170_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE pop.entry_line ADD CONSTRAINT c2171_pk PRIMARY KEY (id)",
    "ALTER TABLE pop.entry_line ADD CONSTRAINT c2172_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE pop.call ADD CONSTRAINT c2173_pk PRIMARY KEY (id)",
    "ALTER TABLE pop.call ADD CONSTRAINT c2174_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE pop.terminal ADD CONSTRAINT c2175_uk UNIQUE (workspace_id,generation_id,code)",
    "ALTER TABLE pop.terminal ADD CONSTRAINT c2176_check CHECK (code ~ '^[A-Z0-9][A-Z0-9_-]{0,29}$')",
    "ALTER TABLE pop.operator ADD CONSTRAINT c2177_uk UNIQUE (workspace_id,generation_id,code)",
    "ALTER TABLE pop.operator ADD CONSTRAINT c2178_check CHECK (code ~ '^[A-Z0-9][A-Z0-9_-]{0,29}$')",
    "ALTER TABLE pop.entry ADD CONSTRAINT c2179_uk UNIQUE (workspace_id,generation_id,entry_no)",
    "ALTER TABLE pop.entry ADD CONSTRAINT c2180_check CHECK (length(btrim(entry_no)) > 0)",
    "ALTER TABLE pop.call ADD CONSTRAINT c2181_uk UNIQUE (workspace_id,generation_id,call_no)",
    "ALTER TABLE pop.call ADD CONSTRAINT c2182_check CHECK (length(btrim(call_no)) > 0)",
    "ALTER TABLE pop.terminal ADD CONSTRAINT c2183_check CHECK (kind IN ('KIOSK', 'TABLET', 'HANDY') AND mode IN ('PRODUCTION', 'WAREHOUSE'))",
    "ALTER TABLE pop.operator ADD CONSTRAINT c2184_check CHECK (role IN ('PRODUCTION', 'WAREHOUSE', 'BOTH'))",
    "ALTER TABLE pop.session ADD CONSTRAINT c2185_check CHECK (ended_at IS NULL OR ended_at >= started_at)",
    "CREATE UNIQUE INDEX c2186_uidx ON pop.session (workspace_id,generation_id,terminal_id) WHERE ended_at IS NULL",
    "ALTER TABLE pop.scan ADD CONSTRAINT c2188_check CHECK (target_kind IN ('LOT', 'BOX', 'PALLET', 'WORK_ORDER', 'WORKER', 'EQUIPMENT', 'LOCATION', 'MATERIAL_LOT', 'UNKNOWN') AND result IN ('OK', 'WARN', 'REJECT'))",
    "ALTER TABLE pop.scan ADD CONSTRAINT c2189_check CHECK (result = 'OK' OR message IS NOT NULL)",
    "ALTER TABLE pop.entry ADD CONSTRAINT c2191_check CHECK ((target_solution = 'MES' AND entry_kind IN ('ARRIVE', 'START', 'COMPLETE', 'ISSUE', 'PACK', 'RECEIVE', 'DOWNTIME', 'INSPECT', 'CANCEL')) OR (target_solution = 'WMS' AND entry_kind IN ('RECEIVE', 'PUTAWAY', 'PICK', 'ISSUE', 'COUNT', 'MOVE', 'CANCEL')))",
    "ALTER TABLE pop.entry ADD CONSTRAINT c2192_check CHECK ((entry_kind = 'CANCEL') = (cancels_entry_id IS NOT NULL))",
    "ALTER TABLE pop.entry ADD CONSTRAINT c2193_check CHECK ((qty IS NULL OR qty >= 0) AND (good_qty IS NULL OR good_qty >= 0) AND (defect_qty IS NULL OR defect_qty >= 0))",
    "ALTER TABLE pop.entry ADD CONSTRAINT c2194_check CHECK (NOT (cancels_entry_id IS NOT NULL AND resubmit_of_id IS NOT NULL))",
    "CREATE UNIQUE INDEX c2195_uidx ON pop.entry (workspace_id,generation_id,cancels_entry_id) WHERE cancels_entry_id IS NOT NULL",
    "ALTER TABLE pop.entry_line ADD CONSTRAINT c2198_uk UNIQUE (workspace_id,generation_id,entry_id,line_no)",
    "ALTER TABLE pop.entry_line ADD CONSTRAINT c2199_check CHECK (line_no >= 1 AND line_kind IN ('DEFECT', 'INSPECT', 'COUNT') AND (value IS NOT NULL OR pass_value IS NOT NULL))",
    "ALTER TABLE pop.call ADD CONSTRAINT c2200_check CHECK (call_kind IN ('MATERIAL', 'QUALITY', 'MAINTENANCE', 'SUPERVISOR') AND status IN ('OPEN', 'ACK', 'DONE'))",
    "ALTER TABLE pop.call ADD CONSTRAINT c2201_check CHECK (((status = 'OPEN') = (acked_at IS NULL)) AND ((status = 'DONE') = (done_at IS NOT NULL)) AND (acked_at IS NULL OR acked_at >= raised_at) AND (done_at IS NULL OR done_at >= acked_at))",
    "CREATE UNIQUE INDEX c2202_uidx ON pop.call (workspace_id,generation_id,terminal_id,call_kind) WHERE status <> 'DONE'",
    "CREATE INDEX c2203_idx ON pop.scan (workspace_id,generation_id,session_id,scanned_at)",
    "CREATE INDEX c2204_idx ON pop.entry (workspace_id,generation_id,target_solution,confirmed_at)",
    "CREATE INDEX c2205_idx ON pop.entry (workspace_id,generation_id,session_id)",
    "CREATE INDEX c2206_idx ON pop.entry_line (workspace_id,generation_id,entry_id)",
    "CREATE INDEX c2207_idx ON pop.call (workspace_id,generation_id,status,raised_at)",
    "ALTER TABLE pop.terminal ADD CONSTRAINT r759_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE pop.operator ADD CONSTRAINT r760_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE pop.session ADD CONSTRAINT r761_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE pop.scan ADD CONSTRAINT r762_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE pop.entry ADD CONSTRAINT r763_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE pop.entry_line ADD CONSTRAINT r764_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE pop.call ADD CONSTRAINT r765_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE pop.session ADD CONSTRAINT r766_fk FOREIGN KEY (workspace_id,generation_id,terminal_id) REFERENCES pop.terminal (workspace_id,generation_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE pop.session ADD CONSTRAINT r767_fk FOREIGN KEY (workspace_id,generation_id,operator_id) REFERENCES pop.operator (workspace_id,generation_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE pop.scan ADD CONSTRAINT r768_fk FOREIGN KEY (workspace_id,generation_id,session_id) REFERENCES pop.session (workspace_id,generation_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE pop.entry ADD CONSTRAINT r769_fk FOREIGN KEY (workspace_id,generation_id,session_id) REFERENCES pop.session (workspace_id,generation_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE pop.entry ADD CONSTRAINT r770_fk FOREIGN KEY (workspace_id,generation_id,cancels_entry_id) REFERENCES pop.entry (workspace_id,generation_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE pop.entry ADD CONSTRAINT r771_fk FOREIGN KEY (workspace_id,generation_id,resubmit_of_id) REFERENCES pop.entry (workspace_id,generation_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE pop.entry_line ADD CONSTRAINT r772_fk FOREIGN KEY (workspace_id,generation_id,entry_id) REFERENCES pop.entry (workspace_id,generation_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE pop.call ADD CONSTRAINT r773_fk FOREIGN KEY (workspace_id,generation_id,terminal_id) REFERENCES pop.terminal (workspace_id,generation_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE pop.call ADD CONSTRAINT r774_fk FOREIGN KEY (workspace_id,generation_id,operator_id) REFERENCES pop.operator (workspace_id,generation_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
]
DROPS = [
    "ALTER TABLE pop.call DROP CONSTRAINT r774_fk",
    "ALTER TABLE pop.call DROP CONSTRAINT r773_fk",
    "ALTER TABLE pop.entry_line DROP CONSTRAINT r772_fk",
    "ALTER TABLE pop.entry DROP CONSTRAINT r771_fk",
    "ALTER TABLE pop.entry DROP CONSTRAINT r770_fk",
    "ALTER TABLE pop.entry DROP CONSTRAINT r769_fk",
    "ALTER TABLE pop.scan DROP CONSTRAINT r768_fk",
    "ALTER TABLE pop.session DROP CONSTRAINT r767_fk",
    "ALTER TABLE pop.session DROP CONSTRAINT r766_fk",
    "ALTER TABLE pop.call DROP CONSTRAINT r765_fk",
    "ALTER TABLE pop.entry_line DROP CONSTRAINT r764_fk",
    "ALTER TABLE pop.entry DROP CONSTRAINT r763_fk",
    "ALTER TABLE pop.scan DROP CONSTRAINT r762_fk",
    "ALTER TABLE pop.session DROP CONSTRAINT r761_fk",
    "ALTER TABLE pop.operator DROP CONSTRAINT r760_fk",
    "ALTER TABLE pop.terminal DROP CONSTRAINT r759_fk",
    "DROP INDEX pop.c2207_idx",
    "DROP INDEX pop.c2206_idx",
    "DROP INDEX pop.c2205_idx",
    "DROP INDEX pop.c2204_idx",
    "DROP INDEX pop.c2203_idx",
    "DROP INDEX pop.c2202_uidx",
    "ALTER TABLE pop.call DROP CONSTRAINT c2201_check",
    "ALTER TABLE pop.call DROP CONSTRAINT c2200_check",
    "ALTER TABLE pop.entry_line DROP CONSTRAINT c2199_check",
    "ALTER TABLE pop.entry_line DROP CONSTRAINT c2198_uk",
    "DROP INDEX pop.c2195_uidx",
    "ALTER TABLE pop.entry DROP CONSTRAINT c2194_check",
    "ALTER TABLE pop.entry DROP CONSTRAINT c2193_check",
    "ALTER TABLE pop.entry DROP CONSTRAINT c2192_check",
    "ALTER TABLE pop.entry DROP CONSTRAINT c2191_check",
    "ALTER TABLE pop.scan DROP CONSTRAINT c2189_check",
    "ALTER TABLE pop.scan DROP CONSTRAINT c2188_check",
    "DROP INDEX pop.c2186_uidx",
    "ALTER TABLE pop.session DROP CONSTRAINT c2185_check",
    "ALTER TABLE pop.operator DROP CONSTRAINT c2184_check",
    "ALTER TABLE pop.terminal DROP CONSTRAINT c2183_check",
    "ALTER TABLE pop.call DROP CONSTRAINT c2182_check",
    "ALTER TABLE pop.call DROP CONSTRAINT c2181_uk",
    "ALTER TABLE pop.entry DROP CONSTRAINT c2180_check",
    "ALTER TABLE pop.entry DROP CONSTRAINT c2179_uk",
    "ALTER TABLE pop.operator DROP CONSTRAINT c2178_check",
    "ALTER TABLE pop.operator DROP CONSTRAINT c2177_uk",
    "ALTER TABLE pop.terminal DROP CONSTRAINT c2176_check",
    "ALTER TABLE pop.terminal DROP CONSTRAINT c2175_uk",
    "ALTER TABLE pop.call DROP CONSTRAINT c2174_uk",
    "ALTER TABLE pop.call DROP CONSTRAINT c2173_pk",
    "ALTER TABLE pop.entry_line DROP CONSTRAINT c2172_uk",
    "ALTER TABLE pop.entry_line DROP CONSTRAINT c2171_pk",
    "ALTER TABLE pop.entry DROP CONSTRAINT c2170_uk",
    "ALTER TABLE pop.entry DROP CONSTRAINT c2169_pk",
    "ALTER TABLE pop.scan DROP CONSTRAINT c2168_uk",
    "ALTER TABLE pop.scan DROP CONSTRAINT c2167_pk",
    "ALTER TABLE pop.session DROP CONSTRAINT c2166_uk",
    "ALTER TABLE pop.session DROP CONSTRAINT c2165_pk",
    "ALTER TABLE pop.operator DROP CONSTRAINT c2164_uk",
    "ALTER TABLE pop.operator DROP CONSTRAINT c2163_pk",
    "ALTER TABLE pop.terminal DROP CONSTRAINT c2162_uk",
    "ALTER TABLE pop.terminal DROP CONSTRAINT c2161_pk",
    "DROP TABLE pop.call",
    "DROP TABLE pop.entry_line",
    "DROP TABLE pop.entry",
    "DROP TABLE pop.scan",
    "DROP TABLE pop.session",
    "DROP TABLE pop.operator",
    "DROP TABLE pop.terminal",
    "DROP SCHEMA pop",
]
# 모듈 키: (표, 제약 이름, 옛 식, 새 식)
MODULE_CHECKS = [
    (
        "core.workspace_module",
        "c22_check",
        "module_key IN ('core','mes','erp','fems','qms','wms','bems','spc', 'gw', 'cmms', 'hr', 'flow')",
        "module_key IN ('core','mes','erp','fems','qms','wms','bems','spc', 'gw', 'cmms', 'hr', 'flow', 'pop')",
    ),
    (
        "core.app_review",
        "c856_check",
        "module_key IN ('mes', 'erp', 'fems', 'qms', 'wms', 'bems', 'spc', 'gw', 'cmms', 'hr', 'flow')",
        "module_key IN ('mes', 'erp', 'fems', 'qms', 'wms', 'bems', 'spc', 'gw', 'cmms', 'hr', 'flow', 'pop')",
    ),
]
MODULE_KEY = "pop"


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)
    for table, name, _old, new in MODULE_CHECKS:
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT {name}")
        op.execute(f"ALTER TABLE {table} ADD CONSTRAINT {name} CHECK ({new})")


def downgrade() -> None:
    # 이 revision이 더한 모듈 키의 행을 먼저 지운다. 시드가 `MODULE_KEYS`대로 만들어 두므로
    # 남겨 두면 옛 CHECK 복원이 걸려 멈춘다. **올리기는 행을 건드리지 않는다** — 올리기에서
    # 넣으면 "고정 커밋에서 head로 올려도 데이터가 그대로인가" 검사가 깨진다(POP-1a).
    if MODULE_KEY:
        op.execute(f"DELETE FROM core.app_review WHERE module_key = '{MODULE_KEY}'")
        op.execute(
            f"DELETE FROM core.workspace_module WHERE module_key = '{MODULE_KEY}'"
        )
    for table, name, old, _new in MODULE_CHECKS:
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT {name}")
        op.execute(f"ALTER TABLE {table} ADD CONSTRAINT {name} CHECK ({old})")
    for statement in DROPS:
        op.execute(statement)
