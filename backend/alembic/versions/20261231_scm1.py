"""SCM-1a 공급망 스키마.

설계 schema.json 0.41.0(SCM-1a)에서 tools/build_migration.py로 생성했다. 실행할 때 JSON을 읽지 않는다.
c·r 번호는 schema.json의 constraints·relations 순번이다. SERVICE/DB_POLICY는 서비스가 지키는 규칙이라 DB 제약이 아니다.
Source SHA256: 0d890fa87694f27468ce700afaddeffa50cde799533e67e29f3c55e362276c9a
"""

from alembic import op

revision = "scm1"
down_revision = "crm1"
branch_labels = None
depends_on = None

STATEMENTS = [
    "CREATE SCHEMA scm",
    "CREATE TABLE scm.plan_item (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, item_code varchar(40) NOT NULL, item_name varchar(200) NOT NULL, unit varchar(10) NOT NULL, is_planned boolean DEFAULT true NOT NULL, method_pref varchar(10) DEFAULT 'AUTO' NOT NULL, service_level numeric(4,3) DEFAULT 0.95 NOT NULL, lead_time_days integer NOT NULL, moq numeric(18,3), order_multiple numeric(18,3), created_at timestamptz DEFAULT now() NOT NULL)",
    "CREATE TABLE scm.supplier_item (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, item_code varchar(40) NOT NULL, partner_code varchar(40) NOT NULL, priority integer DEFAULT 1 NOT NULL, share_pct numeric(5,2) NOT NULL, contract_lead_time_days integer NOT NULL, valid_from date NOT NULL, created_at timestamptz DEFAULT now() NOT NULL)",
    "CREATE TABLE scm.demand_history (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, item_code varchar(40) NOT NULL, history_month varchar(7) NOT NULL, qty numeric(18,3) NOT NULL, captured_at timestamptz NOT NULL, created_at timestamptz DEFAULT now() NOT NULL)",
    "CREATE TABLE scm.forecast_run (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, run_no varchar(40) NOT NULL, base_month varchar(7) NOT NULL, horizon_months integer DEFAULT 12 NOT NULL, version integer NOT NULL, status varchar(12) DEFAULT 'draft' NOT NULL, confirmed_at timestamptz, created_at timestamptz DEFAULT now() NOT NULL)",
    "CREATE TABLE scm.forecast_line (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, forecast_run_id bigint NOT NULL, item_code varchar(40) NOT NULL, target_month varchar(7) NOT NULL, method varchar(10) NOT NULL, stat_qty numeric(18,3) NOT NULL, adjusted_qty numeric(18,3) NOT NULL, adjust_reason varchar(300), method_mape numeric(7,4), created_at timestamptz DEFAULT now() NOT NULL)",
    "CREATE TABLE scm.sop_plan (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, sop_month varchar(7) NOT NULL, forecast_run_id bigint NOT NULL, version integer NOT NULL, status varchar(12) DEFAULT 'draft' NOT NULL, confirmed_at timestamptz, note varchar(1000), created_at timestamptz DEFAULT now() NOT NULL)",
    "CREATE TABLE scm.sop_line (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, sop_plan_id bigint NOT NULL, item_code varchar(40) NOT NULL, target_month varchar(7) NOT NULL, demand_qty numeric(18,3) NOT NULL, capacity_qty numeric(18,3) NOT NULL, production_qty numeric(18,3) NOT NULL, target_days numeric(6,1) NOT NULL, projected_inventory numeric(18,3) NOT NULL, created_at timestamptz DEFAULT now() NOT NULL)",
    "CREATE TABLE scm.inventory_policy (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, item_code varchar(40) NOT NULL, calc_month varchar(7) NOT NULL, avg_monthly_demand numeric(18,3) NOT NULL, demand_std numeric(18,3) NOT NULL, lead_time_days integer NOT NULL, service_level numeric(4,3) NOT NULL, z_value numeric(5,3) NOT NULL, safety_stock numeric(18,3) NOT NULL, reorder_point numeric(18,3) NOT NULL, status varchar(12) DEFAULT 'proposed' NOT NULL, created_at timestamptz DEFAULT now() NOT NULL)",
    "CREATE TABLE scm.supplier_score (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, score_month varchar(7) NOT NULL, partner_code varchar(40) NOT NULL, po_line_count integer NOT NULL, on_time_rate numeric(5,4) NOT NULL, avg_lead_time_days numeric(6,1) NOT NULL, quality_grade varchar(1), score numeric(5,1) NOT NULL, grade varchar(1) NOT NULL, created_at timestamptz DEFAULT now() NOT NULL)",
    "ALTER TABLE erp.sales_plan ADD COLUMN scm_forecast_ref varchar(40)",
    "ALTER TABLE scm.plan_item ADD CONSTRAINT c2435_pk PRIMARY KEY (id)",
    "ALTER TABLE scm.plan_item ADD CONSTRAINT c2436_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE scm.supplier_item ADD CONSTRAINT c2437_pk PRIMARY KEY (id)",
    "ALTER TABLE scm.supplier_item ADD CONSTRAINT c2438_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE scm.demand_history ADD CONSTRAINT c2439_pk PRIMARY KEY (id)",
    "ALTER TABLE scm.demand_history ADD CONSTRAINT c2440_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE scm.forecast_run ADD CONSTRAINT c2441_pk PRIMARY KEY (id)",
    "ALTER TABLE scm.forecast_run ADD CONSTRAINT c2442_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE scm.forecast_line ADD CONSTRAINT c2443_pk PRIMARY KEY (id)",
    "ALTER TABLE scm.forecast_line ADD CONSTRAINT c2444_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE scm.sop_plan ADD CONSTRAINT c2445_pk PRIMARY KEY (id)",
    "ALTER TABLE scm.sop_plan ADD CONSTRAINT c2446_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE scm.sop_line ADD CONSTRAINT c2447_pk PRIMARY KEY (id)",
    "ALTER TABLE scm.sop_line ADD CONSTRAINT c2448_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE scm.inventory_policy ADD CONSTRAINT c2449_pk PRIMARY KEY (id)",
    "ALTER TABLE scm.inventory_policy ADD CONSTRAINT c2450_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE scm.supplier_score ADD CONSTRAINT c2451_pk PRIMARY KEY (id)",
    "ALTER TABLE scm.supplier_score ADD CONSTRAINT c2452_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE scm.demand_history ADD CONSTRAINT c2453_check CHECK (history_month ~ '^[0-9]{4}-(0[1-9]|1[0-2])$')",
    "ALTER TABLE scm.forecast_run ADD CONSTRAINT c2454_check CHECK (base_month ~ '^[0-9]{4}-(0[1-9]|1[0-2])$')",
    "ALTER TABLE scm.forecast_line ADD CONSTRAINT c2455_check CHECK (target_month ~ '^[0-9]{4}-(0[1-9]|1[0-2])$')",
    "ALTER TABLE scm.sop_plan ADD CONSTRAINT c2456_check CHECK (sop_month ~ '^[0-9]{4}-(0[1-9]|1[0-2])$')",
    "ALTER TABLE scm.sop_line ADD CONSTRAINT c2457_check CHECK (target_month ~ '^[0-9]{4}-(0[1-9]|1[0-2])$')",
    "ALTER TABLE scm.inventory_policy ADD CONSTRAINT c2458_check CHECK (calc_month ~ '^[0-9]{4}-(0[1-9]|1[0-2])$')",
    "ALTER TABLE scm.supplier_score ADD CONSTRAINT c2459_check CHECK (score_month ~ '^[0-9]{4}-(0[1-9]|1[0-2])$')",
    "ALTER TABLE scm.forecast_run ADD CONSTRAINT c2460_uk UNIQUE (workspace_id,generation_id,base_month,version)",
    "ALTER TABLE scm.forecast_run ADD CONSTRAINT c2461_check CHECK (status IN ('draft', 'confirmed', 'superseded') AND version >= 1 AND ((status = 'draft') = (confirmed_at IS NULL)))",
    "CREATE UNIQUE INDEX c2462_uidx ON scm.forecast_run (workspace_id,generation_id,base_month) WHERE status = 'confirmed'",
    "ALTER TABLE scm.sop_plan ADD CONSTRAINT c2463_uk UNIQUE (workspace_id,generation_id,sop_month,version)",
    "ALTER TABLE scm.sop_plan ADD CONSTRAINT c2464_check CHECK (status IN ('draft', 'confirmed', 'superseded') AND version >= 1 AND ((status = 'draft') = (confirmed_at IS NULL)))",
    "CREATE UNIQUE INDEX c2465_uidx ON scm.sop_plan (workspace_id,generation_id,sop_month) WHERE status = 'confirmed'",
    "ALTER TABLE scm.plan_item ADD CONSTRAINT c2466_uk UNIQUE (workspace_id,generation_id,item_code)",
    "ALTER TABLE scm.plan_item ADD CONSTRAINT c2467_check CHECK (method_pref IN ('AUTO', 'MA', 'SES', 'SEASONAL') AND service_level BETWEEN 0.8 AND 0.995 AND lead_time_days BETWEEN 0 AND 365 AND (moq IS NULL OR moq > 0) AND (order_multiple IS NULL OR order_multiple > 0))",
    "ALTER TABLE scm.supplier_item ADD CONSTRAINT c2468_uk UNIQUE (workspace_id,generation_id,item_code,partner_code,valid_from)",
    "ALTER TABLE scm.supplier_item ADD CONSTRAINT c2469_check CHECK (priority >= 1 AND share_pct > 0 AND share_pct <= 100 AND contract_lead_time_days BETWEEN 0 AND 365)",
    "ALTER TABLE scm.demand_history ADD CONSTRAINT c2471_uk UNIQUE (workspace_id,generation_id,item_code,history_month)",
    "ALTER TABLE scm.demand_history ADD CONSTRAINT c2472_check CHECK (qty >= 0)",
    "ALTER TABLE scm.forecast_run ADD CONSTRAINT c2474_uk UNIQUE (workspace_id,generation_id,run_no)",
    "ALTER TABLE scm.forecast_run ADD CONSTRAINT c2475_check CHECK (horizon_months BETWEEN 1 AND 24)",
    "ALTER TABLE scm.forecast_line ADD CONSTRAINT c2477_uk UNIQUE (workspace_id,generation_id,forecast_run_id,item_code,target_month)",
    "ALTER TABLE scm.forecast_line ADD CONSTRAINT c2478_check CHECK (method IN ('MA', 'SES', 'SEASONAL') AND stat_qty >= 0 AND adjusted_qty >= 0 AND (method_mape IS NULL OR method_mape >= 0))",
    "ALTER TABLE scm.forecast_line ADD CONSTRAINT c2479_check CHECK (adjusted_qty = stat_qty OR length(btrim(adjust_reason)) >= 2)",
    "ALTER TABLE scm.sop_line ADD CONSTRAINT c2481_uk UNIQUE (workspace_id,generation_id,sop_plan_id,item_code,target_month)",
    "ALTER TABLE scm.sop_line ADD CONSTRAINT c2482_check CHECK (demand_qty >= 0 AND capacity_qty >= 0 AND production_qty >= 0 AND target_days >= 0)",
    "ALTER TABLE scm.inventory_policy ADD CONSTRAINT c2484_check CHECK (service_level BETWEEN 0.8 AND 0.995 AND z_value > 0 AND safety_stock >= 0 AND reorder_point >= safety_stock AND demand_std >= 0 AND avg_monthly_demand >= 0 AND status IN ('proposed', 'superseded'))",
    "CREATE UNIQUE INDEX c2485_uidx ON scm.inventory_policy (workspace_id,generation_id,item_code) WHERE status = 'proposed'",
    "ALTER TABLE scm.supplier_score ADD CONSTRAINT c2487_uk UNIQUE (workspace_id,generation_id,score_month,partner_code)",
    "ALTER TABLE scm.supplier_score ADD CONSTRAINT c2488_check CHECK (po_line_count >= 0 AND on_time_rate BETWEEN 0 AND 1 AND avg_lead_time_days >= 0 AND score BETWEEN 0 AND 100 AND grade IN ('A', 'B', 'C', 'D') AND (quality_grade IS NULL OR quality_grade IN ('A', 'B', 'C', 'D')))",
    "CREATE INDEX c2490_idx ON scm.forecast_line (workspace_id,generation_id,forecast_run_id)",
    "CREATE INDEX c2491_idx ON scm.sop_line (workspace_id,generation_id,sop_plan_id)",
    "CREATE INDEX c2492_idx ON scm.demand_history (workspace_id,generation_id,history_month)",
    "ALTER TABLE scm.plan_item ADD CONSTRAINT r869_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE scm.supplier_item ADD CONSTRAINT r870_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE scm.demand_history ADD CONSTRAINT r871_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE scm.forecast_run ADD CONSTRAINT r872_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE scm.forecast_line ADD CONSTRAINT r873_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE scm.sop_plan ADD CONSTRAINT r874_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE scm.sop_line ADD CONSTRAINT r875_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE scm.inventory_policy ADD CONSTRAINT r876_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE scm.supplier_score ADD CONSTRAINT r877_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE scm.forecast_line ADD CONSTRAINT r878_fk FOREIGN KEY (workspace_id,generation_id,forecast_run_id) REFERENCES scm.forecast_run (workspace_id,generation_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE scm.sop_plan ADD CONSTRAINT r879_fk FOREIGN KEY (workspace_id,generation_id,forecast_run_id) REFERENCES scm.forecast_run (workspace_id,generation_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE scm.sop_line ADD CONSTRAINT r880_fk FOREIGN KEY (workspace_id,generation_id,sop_plan_id) REFERENCES scm.sop_plan (workspace_id,generation_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
]
DROPS = [
    "ALTER TABLE scm.sop_line DROP CONSTRAINT r880_fk",
    "ALTER TABLE scm.sop_plan DROP CONSTRAINT r879_fk",
    "ALTER TABLE scm.forecast_line DROP CONSTRAINT r878_fk",
    "ALTER TABLE scm.supplier_score DROP CONSTRAINT r877_fk",
    "ALTER TABLE scm.inventory_policy DROP CONSTRAINT r876_fk",
    "ALTER TABLE scm.sop_line DROP CONSTRAINT r875_fk",
    "ALTER TABLE scm.sop_plan DROP CONSTRAINT r874_fk",
    "ALTER TABLE scm.forecast_line DROP CONSTRAINT r873_fk",
    "ALTER TABLE scm.forecast_run DROP CONSTRAINT r872_fk",
    "ALTER TABLE scm.demand_history DROP CONSTRAINT r871_fk",
    "ALTER TABLE scm.supplier_item DROP CONSTRAINT r870_fk",
    "ALTER TABLE scm.plan_item DROP CONSTRAINT r869_fk",
    "DROP INDEX scm.c2492_idx",
    "DROP INDEX scm.c2491_idx",
    "DROP INDEX scm.c2490_idx",
    "ALTER TABLE scm.supplier_score DROP CONSTRAINT c2488_check",
    "ALTER TABLE scm.supplier_score DROP CONSTRAINT c2487_uk",
    "DROP INDEX scm.c2485_uidx",
    "ALTER TABLE scm.inventory_policy DROP CONSTRAINT c2484_check",
    "ALTER TABLE scm.sop_line DROP CONSTRAINT c2482_check",
    "ALTER TABLE scm.sop_line DROP CONSTRAINT c2481_uk",
    "ALTER TABLE scm.forecast_line DROP CONSTRAINT c2479_check",
    "ALTER TABLE scm.forecast_line DROP CONSTRAINT c2478_check",
    "ALTER TABLE scm.forecast_line DROP CONSTRAINT c2477_uk",
    "ALTER TABLE scm.forecast_run DROP CONSTRAINT c2475_check",
    "ALTER TABLE scm.forecast_run DROP CONSTRAINT c2474_uk",
    "ALTER TABLE scm.demand_history DROP CONSTRAINT c2472_check",
    "ALTER TABLE scm.demand_history DROP CONSTRAINT c2471_uk",
    "ALTER TABLE scm.supplier_item DROP CONSTRAINT c2469_check",
    "ALTER TABLE scm.supplier_item DROP CONSTRAINT c2468_uk",
    "ALTER TABLE scm.plan_item DROP CONSTRAINT c2467_check",
    "ALTER TABLE scm.plan_item DROP CONSTRAINT c2466_uk",
    "DROP INDEX scm.c2465_uidx",
    "ALTER TABLE scm.sop_plan DROP CONSTRAINT c2464_check",
    "ALTER TABLE scm.sop_plan DROP CONSTRAINT c2463_uk",
    "DROP INDEX scm.c2462_uidx",
    "ALTER TABLE scm.forecast_run DROP CONSTRAINT c2461_check",
    "ALTER TABLE scm.forecast_run DROP CONSTRAINT c2460_uk",
    "ALTER TABLE scm.supplier_score DROP CONSTRAINT c2459_check",
    "ALTER TABLE scm.inventory_policy DROP CONSTRAINT c2458_check",
    "ALTER TABLE scm.sop_line DROP CONSTRAINT c2457_check",
    "ALTER TABLE scm.sop_plan DROP CONSTRAINT c2456_check",
    "ALTER TABLE scm.forecast_line DROP CONSTRAINT c2455_check",
    "ALTER TABLE scm.forecast_run DROP CONSTRAINT c2454_check",
    "ALTER TABLE scm.demand_history DROP CONSTRAINT c2453_check",
    "ALTER TABLE scm.supplier_score DROP CONSTRAINT c2452_uk",
    "ALTER TABLE scm.supplier_score DROP CONSTRAINT c2451_pk",
    "ALTER TABLE scm.inventory_policy DROP CONSTRAINT c2450_uk",
    "ALTER TABLE scm.inventory_policy DROP CONSTRAINT c2449_pk",
    "ALTER TABLE scm.sop_line DROP CONSTRAINT c2448_uk",
    "ALTER TABLE scm.sop_line DROP CONSTRAINT c2447_pk",
    "ALTER TABLE scm.sop_plan DROP CONSTRAINT c2446_uk",
    "ALTER TABLE scm.sop_plan DROP CONSTRAINT c2445_pk",
    "ALTER TABLE scm.forecast_line DROP CONSTRAINT c2444_uk",
    "ALTER TABLE scm.forecast_line DROP CONSTRAINT c2443_pk",
    "ALTER TABLE scm.forecast_run DROP CONSTRAINT c2442_uk",
    "ALTER TABLE scm.forecast_run DROP CONSTRAINT c2441_pk",
    "ALTER TABLE scm.demand_history DROP CONSTRAINT c2440_uk",
    "ALTER TABLE scm.demand_history DROP CONSTRAINT c2439_pk",
    "ALTER TABLE scm.supplier_item DROP CONSTRAINT c2438_uk",
    "ALTER TABLE scm.supplier_item DROP CONSTRAINT c2437_pk",
    "ALTER TABLE scm.plan_item DROP CONSTRAINT c2436_uk",
    "ALTER TABLE scm.plan_item DROP CONSTRAINT c2435_pk",
    "ALTER TABLE erp.sales_plan DROP COLUMN scm_forecast_ref",
    "DROP TABLE scm.supplier_score",
    "DROP TABLE scm.inventory_policy",
    "DROP TABLE scm.sop_line",
    "DROP TABLE scm.sop_plan",
    "DROP TABLE scm.forecast_line",
    "DROP TABLE scm.forecast_run",
    "DROP TABLE scm.demand_history",
    "DROP TABLE scm.supplier_item",
    "DROP TABLE scm.plan_item",
    "DROP SCHEMA scm",
]
# 모듈 키: (표, 제약 이름, 옛 식, 새 식)
MODULE_CHECKS = [
    (
        "core.workspace_module",
        "c22_check",
        "module_key IN ('core','mes','erp','fems','qms','wms','bems','spc', 'gw', 'cmms', 'hr', 'flow', 'pop', 'tms', 'plm', 'crm')",
        "module_key IN ('core','mes','erp','fems','qms','wms','bems','spc', 'gw', 'cmms', 'hr', 'flow', 'pop', 'tms', 'plm', 'crm', 'scm')",
    ),
    (
        "core.app_review",
        "c856_check",
        "module_key IN ('mes', 'erp', 'fems', 'qms', 'wms', 'bems', 'spc', 'gw', 'cmms', 'hr', 'flow', 'pop', 'tms', 'plm', 'crm')",
        "module_key IN ('mes', 'erp', 'fems', 'qms', 'wms', 'bems', 'spc', 'gw', 'cmms', 'hr', 'flow', 'pop', 'tms', 'plm', 'crm', 'scm')",
    ),
]
MODULE_KEY = "scm"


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
