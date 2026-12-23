// K 패턴 엔진 (DSN-22 5장) — 현장 단말 화면의 공통 뼈대.
// 스캔 칸은 **늘 커서를 가진다**. USB 스캐너는 키보드처럼 글자를 넣고 Enter를 치므로
// 포커스만 잡아 두면 코드 없이 그대로 동작한다. 스캐너가 없는 방문자를 위해
// 숫자판과 "고르기"를 함께 둔다 — 둘 다 같은 칸에 글자를 넣을 뿐이다.
import "./terminal.css";
import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";

export function ScanField({
  label,
  value,
  onChange,
  onSubmit,
  disabled,
  submitLabel = "확인",
  suggestions = [],
  keypad = true,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  onSubmit: (value: string) => void;
  disabled?: boolean;
  submitLabel?: string;
  /** 스캐너가 없을 때 고를 수 있는 코드. 데모에서 스캔을 흉내 낸다. */
  suggestions?: { code: string; label: string }[];
  keypad?: boolean;
}) {
  const box = useRef<HTMLInputElement>(null);
  // 단말 화면에서는 커서가 떠나면 다음 스캔이 어디로 갈지 모른다. 항상 되돌린다.
  useEffect(() => {
    box.current?.focus();
  }, [disabled]);

  function send(event: FormEvent) {
    event.preventDefault();
    const code = value.trim().toUpperCase();
    if (code && !disabled) onSubmit(code);
  }

  return (
    <form onSubmit={send}>
      <div className="pop-scan">
        <input
          aria-label={label}
          ref={box}
          value={value}
          placeholder={label}
          autoComplete="off"
          disabled={disabled}
          onChange={(e) => onChange(e.target.value.toUpperCase())}
          onBlur={() => box.current?.focus()}
        />
        <button
          type="submit"
          className="pop-big"
          disabled={disabled || !value.trim()}
        >
          {submitLabel}
        </button>
      </div>
      {keypad && (
        <div className="pop-keypad" role="group" aria-label="숫자판">
          {["1", "2", "3", "4", "5", "6", "7", "8", "9", "-", "0", "←"].map(
            (key) => (
              <button
                key={key}
                type="button"
                className="secondary"
                disabled={disabled}
                onClick={() =>
                  onChange(key === "←" ? value.slice(0, -1) : value + key)
                }
              >
                {key}
              </button>
            ),
          )}
        </div>
      )}
      {suggestions.length > 0 && (
        <p className="pop-note muted">
          스캐너가 없으면 골라서 넣으세요:{" "}
          {suggestions.map((s) => (
            <button
              key={s.code}
              type="button"
              className="link-button"
              disabled={disabled}
              onClick={() => onChange(s.code)}
            >
              {s.label}
            </button>
          ))}
        </p>
      )}
    </form>
  );
}

export function Station({
  title,
  where,
  actions,
  children,
}: {
  title: string;
  where: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="pop-station">
      <header>
        <h1>{title}</h1>
        <span className="pop-where">{where}</span>
        {actions}
      </header>
      {children}
    </div>
  );
}

/** 단말 고르기 — 진짜 단말은 자기 코드를 알지만, 둘러보는 사람은 골라야 한다. */
export function useTerminal(codes: string[]) {
  const [code, setCode] = useState("");
  useEffect(() => {
    if (!code && codes.length) setCode(codes[0]);
  }, [codes, code]);
  return [code, setCode] as const;
}
