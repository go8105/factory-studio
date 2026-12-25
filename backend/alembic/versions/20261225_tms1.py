"""TMS-1a 운송관리 스키마.

설계 schema.json 0.38.0(TMS-1a)에서 tools/build_migration.py로 생성했다. 실행할 때 JSON을 읽지 않는다.
c·r 번호는 schema.json의 constraints·relations 순번이다. SERVICE/DB_POLICY는 서비스가 지키는 규칙이라 DB 제약이 아니다.
Source SHA256: 0437cbef2a49f55336ade25b047c8a99fc820afa6c8c6c5d625076e3aa72f8aa
"""

from alembic import op

revision = "tms1"
down_revision = "pop2"
branch_labels = None
depends_on = None

STATEMENTS = [
    "CREATE SCHEMA tms",
    "CREATE TABLE tms.carrier (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, code varchar(30) NOT NULL, name varchar(200) NOT NULL, erp_partner_code varchar(40), phone varchar(30), is_active boolean DEFAULT true NOT NULL, created_at timestamptz DEFAULT now() NOT NULL)",
    "CREATE TABLE tms.vehicle (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, vehicle_no varchar(20) NOT NULL, ownership varchar(5) NOT NULL, carrier_id bigint, tonnage numeric(5,1) NOT NULL, max_weight_kg numeric(10,1) NOT NULL, max_volume_m3 numeric(8,2) NOT NULL, is_active boolean DEFAULT true NOT NULL, created_at timestamptz DEFAULT now() NOT NULL)",
    "CREATE TABLE tms.driver (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, code varchar(30) NOT NULL, name varchar(60) NOT NULL, phone varchar(30), carrier_id bigint, is_active boolean DEFAULT true NOT NULL, created_at timestamptz DEFAULT now() NOT NULL)",
    "CREATE TABLE tms.zone (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, code varchar(30) NOT NULL, name varchar(100) NOT NULL, is_active boolean DEFAULT true NOT NULL, created_at timestamptz DEFAULT now() NOT NULL)",
    "CREATE TABLE tms.delivery_point (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, code varchar(30) NOT NULL, partner_code varchar(40) NOT NULL, name varchar(200) NOT NULL, address varchar(300) NOT NULL, zone_id bigint NOT NULL, unload_note varchar(300), is_active boolean DEFAULT true NOT NULL, created_at timestamptz DEFAULT now() NOT NULL)",
    "CREATE TABLE tms.freight_rate (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, zone_id bigint NOT NULL, tonnage numeric(5,1) NOT NULL, base_rate numeric(18,2) NOT NULL, extra_stop_rate numeric(18,2) NOT NULL, waiting_rate_per_hour numeric(18,2) NOT NULL, currency varchar(3) DEFAULT 'KRW' NOT NULL, valid_from date NOT NULL, created_at timestamptz DEFAULT now() NOT NULL)",
    "CREATE TABLE tms.dispatch (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, dispatch_no varchar(40) NOT NULL, dispatch_on date NOT NULL, direction varchar(8) NOT NULL, vehicle_id bigint NOT NULL, driver_id bigint NOT NULL, status varchar(10) DEFAULT 'PLANNED' NOT NULL, loaded_at timestamptz, departed_at timestamptz, completed_at timestamptz, total_weight_kg numeric(12,1), total_volume_m3 numeric(10,2), settlement_id bigint, cancel_reason varchar(300), created_at timestamptz DEFAULT now() NOT NULL)",
    "CREATE TABLE tms.dispatch_stop (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, dispatch_id bigint NOT NULL, seq integer NOT NULL, kind varchar(8) NOT NULL, delivery_point_id bigint NOT NULL, shipment_order_no varchar(40), po_no varchar(40), inbound_notice_no varchar(40), weight_kg numeric(12,1) NOT NULL, volume_m3 numeric(10,2), status varchar(10) DEFAULT 'PENDING' NOT NULL, loaded_at timestamptz, arrived_at timestamptz, finished_at timestamptz, receiver_name varchar(60), fail_reason varchar(10), note varchar(300), created_at timestamptz DEFAULT now() NOT NULL)",
    "CREATE TABLE tms.dispatch_charge (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, dispatch_id bigint NOT NULL, kind varchar(10) NOT NULL, amount numeric(18,2) NOT NULL, currency varchar(3) DEFAULT 'KRW' NOT NULL, note varchar(300), created_at timestamptz DEFAULT now() NOT NULL)",
    "CREATE TABLE tms.settlement (id bigint GENERATED ALWAYS AS IDENTITY NOT NULL, workspace_id bigint NOT NULL, generation_id bigint NOT NULL, settlement_no varchar(40) NOT NULL, carrier_id bigint NOT NULL, settle_month varchar(7) NOT NULL, total_amount numeric(18,2) NOT NULL, currency varchar(3) DEFAULT 'KRW' NOT NULL, status varchar(10) DEFAULT 'draft' NOT NULL, confirmed_at timestamptz, cancel_reason varchar(300), created_at timestamptz DEFAULT now() NOT NULL)",
    "ALTER TABLE tms.carrier ADD CONSTRAINT c2208_pk PRIMARY KEY (id)",
    "ALTER TABLE tms.carrier ADD CONSTRAINT c2209_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE tms.vehicle ADD CONSTRAINT c2210_pk PRIMARY KEY (id)",
    "ALTER TABLE tms.vehicle ADD CONSTRAINT c2211_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE tms.driver ADD CONSTRAINT c2212_pk PRIMARY KEY (id)",
    "ALTER TABLE tms.driver ADD CONSTRAINT c2213_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE tms.zone ADD CONSTRAINT c2214_pk PRIMARY KEY (id)",
    "ALTER TABLE tms.zone ADD CONSTRAINT c2215_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE tms.delivery_point ADD CONSTRAINT c2216_pk PRIMARY KEY (id)",
    "ALTER TABLE tms.delivery_point ADD CONSTRAINT c2217_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE tms.freight_rate ADD CONSTRAINT c2218_pk PRIMARY KEY (id)",
    "ALTER TABLE tms.freight_rate ADD CONSTRAINT c2219_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE tms.dispatch ADD CONSTRAINT c2220_pk PRIMARY KEY (id)",
    "ALTER TABLE tms.dispatch ADD CONSTRAINT c2221_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE tms.dispatch_stop ADD CONSTRAINT c2222_pk PRIMARY KEY (id)",
    "ALTER TABLE tms.dispatch_stop ADD CONSTRAINT c2223_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE tms.dispatch_charge ADD CONSTRAINT c2224_pk PRIMARY KEY (id)",
    "ALTER TABLE tms.dispatch_charge ADD CONSTRAINT c2225_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE tms.settlement ADD CONSTRAINT c2226_pk PRIMARY KEY (id)",
    "ALTER TABLE tms.settlement ADD CONSTRAINT c2227_uk UNIQUE (workspace_id,generation_id,id)",
    "ALTER TABLE tms.carrier ADD CONSTRAINT c2228_uk UNIQUE (workspace_id,generation_id,code)",
    "ALTER TABLE tms.carrier ADD CONSTRAINT c2229_check CHECK (code ~ '^[A-Z0-9][A-Z0-9_-]{0,29}$')",
    "ALTER TABLE tms.driver ADD CONSTRAINT c2230_uk UNIQUE (workspace_id,generation_id,code)",
    "ALTER TABLE tms.driver ADD CONSTRAINT c2231_check CHECK (code ~ '^[A-Z0-9][A-Z0-9_-]{0,29}$')",
    "ALTER TABLE tms.zone ADD CONSTRAINT c2232_uk UNIQUE (workspace_id,generation_id,code)",
    "ALTER TABLE tms.zone ADD CONSTRAINT c2233_check CHECK (code ~ '^[A-Z0-9][A-Z0-9_-]{0,29}$')",
    "ALTER TABLE tms.delivery_point ADD CONSTRAINT c2234_uk UNIQUE (workspace_id,generation_id,code)",
    "ALTER TABLE tms.delivery_point ADD CONSTRAINT c2235_check CHECK (code ~ '^[A-Z0-9][A-Z0-9_-]{0,29}$')",
    "ALTER TABLE tms.dispatch ADD CONSTRAINT c2236_uk UNIQUE (workspace_id,generation_id,dispatch_no)",
    "ALTER TABLE tms.dispatch ADD CONSTRAINT c2237_check CHECK (length(btrim(dispatch_no)) > 0)",
    "ALTER TABLE tms.settlement ADD CONSTRAINT c2238_uk UNIQUE (workspace_id,generation_id,settlement_no)",
    "ALTER TABLE tms.settlement ADD CONSTRAINT c2239_check CHECK (length(btrim(settlement_no)) > 0)",
    "ALTER TABLE tms.freight_rate ADD CONSTRAINT c2240_check CHECK (currency = 'KRW')",
    "ALTER TABLE tms.dispatch_charge ADD CONSTRAINT c2241_check CHECK (currency = 'KRW')",
    "ALTER TABLE tms.settlement ADD CONSTRAINT c2242_check CHECK (currency = 'KRW')",
    "ALTER TABLE tms.vehicle ADD CONSTRAINT c2243_uk UNIQUE (workspace_id,generation_id,vehicle_no)",
    "ALTER TABLE tms.vehicle ADD CONSTRAINT c2244_check CHECK (ownership IN ('OWN', 'HIRED') AND ((ownership = 'HIRED') = (carrier_id IS NOT NULL)))",
    "ALTER TABLE tms.vehicle ADD CONSTRAINT c2245_check CHECK (tonnage > 0 AND max_weight_kg > 0 AND max_volume_m3 > 0)",
    "ALTER TABLE tms.freight_rate ADD CONSTRAINT c2246_uk UNIQUE (workspace_id,generation_id,zone_id,tonnage,valid_from)",
    "ALTER TABLE tms.freight_rate ADD CONSTRAINT c2247_check CHECK (tonnage > 0 AND base_rate >= 0 AND extra_stop_rate >= 0 AND waiting_rate_per_hour >= 0)",
    "ALTER TABLE tms.dispatch ADD CONSTRAINT c2248_check CHECK (direction IN ('OUTBOUND', 'INBOUND') AND status IN ('PLANNED', 'LOADED', 'DEPARTED', 'COMPLETED', 'CANCELLED'))",
    "ALTER TABLE tms.dispatch ADD CONSTRAINT c2249_check CHECK ((status = 'PLANNED' AND loaded_at IS NULL AND departed_at IS NULL) OR (status = 'LOADED' AND loaded_at IS NOT NULL AND departed_at IS NULL) OR (status = 'DEPARTED' AND departed_at >= loaded_at AND completed_at IS NULL) OR (status = 'COMPLETED' AND completed_at >= departed_at) OR (status = 'CANCELLED' AND departed_at IS NULL AND length(btrim(cancel_reason)) > 0))",
    "ALTER TABLE tms.dispatch_stop ADD CONSTRAINT c2252_uk UNIQUE (workspace_id,generation_id,dispatch_id,seq)",
    "ALTER TABLE tms.dispatch_stop ADD CONSTRAINT c2253_check CHECK ((kind = 'DELIVERY' AND shipment_order_no IS NOT NULL AND po_no IS NULL AND inbound_notice_no IS NULL) OR (kind = 'PICKUP' AND shipment_order_no IS NULL AND (po_no IS NOT NULL OR inbound_notice_no IS NOT NULL)))",
    "ALTER TABLE tms.dispatch_stop ADD CONSTRAINT c2254_check CHECK (status IN ('PENDING', 'LOADED', 'ARRIVED', 'DELIVERED', 'PARTIAL', 'FAILED', 'CANCELLED') AND weight_kg >= 0 AND (volume_m3 IS NULL OR volume_m3 >= 0))",
    "ALTER TABLE tms.dispatch_stop ADD CONSTRAINT c2255_check CHECK (((status IN ('DELIVERED', 'PARTIAL')) = (receiver_name IS NOT NULL AND length(btrim(receiver_name)) > 0)) AND ((status = 'FAILED') = (fail_reason IS NOT NULL)) AND ((status IN ('DELIVERED', 'PARTIAL', 'FAILED')) = (finished_at IS NOT NULL)) AND (fail_reason IS NULL OR fail_reason IN ('ABSENT', 'REFUSED', 'DAMAGED', 'OTHER')))",
    "CREATE UNIQUE INDEX c2256_uidx ON tms.dispatch_stop (workspace_id,generation_id,shipment_order_no) WHERE shipment_order_no IS NOT NULL AND status NOT IN ('FAILED', 'CANCELLED')",
    "ALTER TABLE tms.dispatch_charge ADD CONSTRAINT c2258_check CHECK (kind IN ('BASE', 'EXTRA_STOP', 'WAITING', 'TOLL', 'FUEL', 'OTHER') AND amount >= 0)",
    "ALTER TABLE tms.settlement ADD CONSTRAINT c2260_check CHECK (settle_month ~ '^[0-9]{4}-(0[1-9]|1[0-2])$')",
    "ALTER TABLE tms.settlement ADD CONSTRAINT c2261_check CHECK (total_amount >= 0 AND ((status = 'draft' AND confirmed_at IS NULL) OR (status = 'confirmed' AND confirmed_at IS NOT NULL) OR (status = 'cancelled' AND length(btrim(cancel_reason)) > 0)))",
    "CREATE UNIQUE INDEX c2262_uidx ON tms.settlement (workspace_id,generation_id,carrier_id,settle_month) WHERE status = 'confirmed'",
    "CREATE INDEX c2264_idx ON tms.vehicle (workspace_id,generation_id,carrier_id)",
    "CREATE INDEX c2265_idx ON tms.delivery_point (workspace_id,generation_id,zone_id)",
    "CREATE INDEX c2266_idx ON tms.dispatch (workspace_id,generation_id,dispatch_on,status)",
    "CREATE INDEX c2267_idx ON tms.dispatch_stop (workspace_id,generation_id,dispatch_id)",
    "CREATE INDEX c2268_idx ON tms.dispatch_charge (workspace_id,generation_id,dispatch_id)",
    "CREATE INDEX c2269_idx ON tms.settlement (workspace_id,generation_id,carrier_id)",
    "ALTER TABLE tms.carrier ADD CONSTRAINT r775_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE tms.vehicle ADD CONSTRAINT r776_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE tms.driver ADD CONSTRAINT r777_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE tms.zone ADD CONSTRAINT r778_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE tms.delivery_point ADD CONSTRAINT r779_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE tms.freight_rate ADD CONSTRAINT r780_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE tms.dispatch ADD CONSTRAINT r781_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE tms.dispatch_stop ADD CONSTRAINT r782_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE tms.dispatch_charge ADD CONSTRAINT r783_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE tms.settlement ADD CONSTRAINT r784_fk FOREIGN KEY (workspace_id,generation_id) REFERENCES core.data_generation (workspace_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE tms.vehicle ADD CONSTRAINT r785_fk FOREIGN KEY (workspace_id,generation_id,carrier_id) REFERENCES tms.carrier (workspace_id,generation_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE tms.driver ADD CONSTRAINT r786_fk FOREIGN KEY (workspace_id,generation_id,carrier_id) REFERENCES tms.carrier (workspace_id,generation_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE tms.delivery_point ADD CONSTRAINT r787_fk FOREIGN KEY (workspace_id,generation_id,zone_id) REFERENCES tms.zone (workspace_id,generation_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE tms.freight_rate ADD CONSTRAINT r788_fk FOREIGN KEY (workspace_id,generation_id,zone_id) REFERENCES tms.zone (workspace_id,generation_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE tms.dispatch ADD CONSTRAINT r789_fk FOREIGN KEY (workspace_id,generation_id,vehicle_id) REFERENCES tms.vehicle (workspace_id,generation_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE tms.dispatch ADD CONSTRAINT r790_fk FOREIGN KEY (workspace_id,generation_id,driver_id) REFERENCES tms.driver (workspace_id,generation_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE tms.dispatch ADD CONSTRAINT r791_fk FOREIGN KEY (workspace_id,generation_id,settlement_id) REFERENCES tms.settlement (workspace_id,generation_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE tms.dispatch_stop ADD CONSTRAINT r792_fk FOREIGN KEY (workspace_id,generation_id,dispatch_id) REFERENCES tms.dispatch (workspace_id,generation_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE tms.dispatch_stop ADD CONSTRAINT r793_fk FOREIGN KEY (workspace_id,generation_id,delivery_point_id) REFERENCES tms.delivery_point (workspace_id,generation_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE tms.dispatch_charge ADD CONSTRAINT r794_fk FOREIGN KEY (workspace_id,generation_id,dispatch_id) REFERENCES tms.dispatch (workspace_id,generation_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
    "ALTER TABLE tms.settlement ADD CONSTRAINT r795_fk FOREIGN KEY (workspace_id,generation_id,carrier_id) REFERENCES tms.carrier (workspace_id,generation_id,id) ON DELETE RESTRICT ON UPDATE RESTRICT",
]
DROPS = [
    "ALTER TABLE tms.settlement DROP CONSTRAINT r795_fk",
    "ALTER TABLE tms.dispatch_charge DROP CONSTRAINT r794_fk",
    "ALTER TABLE tms.dispatch_stop DROP CONSTRAINT r793_fk",
    "ALTER TABLE tms.dispatch_stop DROP CONSTRAINT r792_fk",
    "ALTER TABLE tms.dispatch DROP CONSTRAINT r791_fk",
    "ALTER TABLE tms.dispatch DROP CONSTRAINT r790_fk",
    "ALTER TABLE tms.dispatch DROP CONSTRAINT r789_fk",
    "ALTER TABLE tms.freight_rate DROP CONSTRAINT r788_fk",
    "ALTER TABLE tms.delivery_point DROP CONSTRAINT r787_fk",
    "ALTER TABLE tms.driver DROP CONSTRAINT r786_fk",
    "ALTER TABLE tms.vehicle DROP CONSTRAINT r785_fk",
    "ALTER TABLE tms.settlement DROP CONSTRAINT r784_fk",
    "ALTER TABLE tms.dispatch_charge DROP CONSTRAINT r783_fk",
    "ALTER TABLE tms.dispatch_stop DROP CONSTRAINT r782_fk",
    "ALTER TABLE tms.dispatch DROP CONSTRAINT r781_fk",
    "ALTER TABLE tms.freight_rate DROP CONSTRAINT r780_fk",
    "ALTER TABLE tms.delivery_point DROP CONSTRAINT r779_fk",
    "ALTER TABLE tms.zone DROP CONSTRAINT r778_fk",
    "ALTER TABLE tms.driver DROP CONSTRAINT r777_fk",
    "ALTER TABLE tms.vehicle DROP CONSTRAINT r776_fk",
    "ALTER TABLE tms.carrier DROP CONSTRAINT r775_fk",
    "DROP INDEX tms.c2269_idx",
    "DROP INDEX tms.c2268_idx",
    "DROP INDEX tms.c2267_idx",
    "DROP INDEX tms.c2266_idx",
    "DROP INDEX tms.c2265_idx",
    "DROP INDEX tms.c2264_idx",
    "DROP INDEX tms.c2262_uidx",
    "ALTER TABLE tms.settlement DROP CONSTRAINT c2261_check",
    "ALTER TABLE tms.settlement DROP CONSTRAINT c2260_check",
    "ALTER TABLE tms.dispatch_charge DROP CONSTRAINT c2258_check",
    "DROP INDEX tms.c2256_uidx",
    "ALTER TABLE tms.dispatch_stop DROP CONSTRAINT c2255_check",
    "ALTER TABLE tms.dispatch_stop DROP CONSTRAINT c2254_check",
    "ALTER TABLE tms.dispatch_stop DROP CONSTRAINT c2253_check",
    "ALTER TABLE tms.dispatch_stop DROP CONSTRAINT c2252_uk",
    "ALTER TABLE tms.dispatch DROP CONSTRAINT c2249_check",
    "ALTER TABLE tms.dispatch DROP CONSTRAINT c2248_check",
    "ALTER TABLE tms.freight_rate DROP CONSTRAINT c2247_check",
    "ALTER TABLE tms.freight_rate DROP CONSTRAINT c2246_uk",
    "ALTER TABLE tms.vehicle DROP CONSTRAINT c2245_check",
    "ALTER TABLE tms.vehicle DROP CONSTRAINT c2244_check",
    "ALTER TABLE tms.vehicle DROP CONSTRAINT c2243_uk",
    "ALTER TABLE tms.settlement DROP CONSTRAINT c2242_check",
    "ALTER TABLE tms.dispatch_charge DROP CONSTRAINT c2241_check",
    "ALTER TABLE tms.freight_rate DROP CONSTRAINT c2240_check",
    "ALTER TABLE tms.settlement DROP CONSTRAINT c2239_check",
    "ALTER TABLE tms.settlement DROP CONSTRAINT c2238_uk",
    "ALTER TABLE tms.dispatch DROP CONSTRAINT c2237_check",
    "ALTER TABLE tms.dispatch DROP CONSTRAINT c2236_uk",
    "ALTER TABLE tms.delivery_point DROP CONSTRAINT c2235_check",
    "ALTER TABLE tms.delivery_point DROP CONSTRAINT c2234_uk",
    "ALTER TABLE tms.zone DROP CONSTRAINT c2233_check",
    "ALTER TABLE tms.zone DROP CONSTRAINT c2232_uk",
    "ALTER TABLE tms.driver DROP CONSTRAINT c2231_check",
    "ALTER TABLE tms.driver DROP CONSTRAINT c2230_uk",
    "ALTER TABLE tms.carrier DROP CONSTRAINT c2229_check",
    "ALTER TABLE tms.carrier DROP CONSTRAINT c2228_uk",
    "ALTER TABLE tms.settlement DROP CONSTRAINT c2227_uk",
    "ALTER TABLE tms.settlement DROP CONSTRAINT c2226_pk",
    "ALTER TABLE tms.dispatch_charge DROP CONSTRAINT c2225_uk",
    "ALTER TABLE tms.dispatch_charge DROP CONSTRAINT c2224_pk",
    "ALTER TABLE tms.dispatch_stop DROP CONSTRAINT c2223_uk",
    "ALTER TABLE tms.dispatch_stop DROP CONSTRAINT c2222_pk",
    "ALTER TABLE tms.dispatch DROP CONSTRAINT c2221_uk",
    "ALTER TABLE tms.dispatch DROP CONSTRAINT c2220_pk",
    "ALTER TABLE tms.freight_rate DROP CONSTRAINT c2219_uk",
    "ALTER TABLE tms.freight_rate DROP CONSTRAINT c2218_pk",
    "ALTER TABLE tms.delivery_point DROP CONSTRAINT c2217_uk",
    "ALTER TABLE tms.delivery_point DROP CONSTRAINT c2216_pk",
    "ALTER TABLE tms.zone DROP CONSTRAINT c2215_uk",
    "ALTER TABLE tms.zone DROP CONSTRAINT c2214_pk",
    "ALTER TABLE tms.driver DROP CONSTRAINT c2213_uk",
    "ALTER TABLE tms.driver DROP CONSTRAINT c2212_pk",
    "ALTER TABLE tms.vehicle DROP CONSTRAINT c2211_uk",
    "ALTER TABLE tms.vehicle DROP CONSTRAINT c2210_pk",
    "ALTER TABLE tms.carrier DROP CONSTRAINT c2209_uk",
    "ALTER TABLE tms.carrier DROP CONSTRAINT c2208_pk",
    "DROP TABLE tms.settlement",
    "DROP TABLE tms.dispatch_charge",
    "DROP TABLE tms.dispatch_stop",
    "DROP TABLE tms.dispatch",
    "DROP TABLE tms.freight_rate",
    "DROP TABLE tms.delivery_point",
    "DROP TABLE tms.zone",
    "DROP TABLE tms.driver",
    "DROP TABLE tms.vehicle",
    "DROP TABLE tms.carrier",
    "DROP SCHEMA tms",
]
# 모듈 키: (표, 제약 이름, 옛 식, 새 식)
MODULE_CHECKS = [
    (
        "core.workspace_module",
        "c22_check",
        "module_key IN ('core','mes','erp','fems','qms','wms','bems','spc', 'gw', 'cmms', 'hr', 'flow', 'pop')",
        "module_key IN ('core','mes','erp','fems','qms','wms','bems','spc', 'gw', 'cmms', 'hr', 'flow', 'pop', 'tms')",
    ),
    (
        "core.app_review",
        "c856_check",
        "module_key IN ('mes', 'erp', 'fems', 'qms', 'wms', 'bems', 'spc', 'gw', 'cmms', 'hr', 'flow', 'pop')",
        "module_key IN ('mes', 'erp', 'fems', 'qms', 'wms', 'bems', 'spc', 'gw', 'cmms', 'hr', 'flow', 'pop', 'tms')",
    ),
]
MODULE_KEY = "tms"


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
