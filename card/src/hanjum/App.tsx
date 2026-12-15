import { useState, type ReactNode } from 'react'

type IconName = 'soap' | 'bag' | 'reuse' | 'turn' | 'drawer'

const situations: { icon: IconName; title: string; text: string }[] = [
  { icon: 'soap', title: '젖은 비누를 다시 챙길 때', text: '비누 본체는 마른 채로 닫아 둡니다.' },
  { icon: 'bag', title: '배낭과 기내 짐을 줄일 때', text: '액체 용기 대신, 어디서나 파는 고체 비누 하나.' },
  { icon: 'reuse', title: '얇아진 비누 조각', text: '버리지 않고 끝까지 갈아 씁니다.' },
]

const steps: { icon: IconName; number: string; title: string; text: string }[] = [
  { icon: 'soap', number: '01', title: '넣기', text: '시판 고체 비누를 자르지 않고 넣습니다.' },
  { icon: 'turn', number: '02', title: '돌리기', text: '본체를 돌리면 비누 표면만 곱게 갈립니다.' },
  { icon: 'drawer', number: '03', title: '덜어 쓰기', text: '분리형 가루통에서 필요한 만큼 덜어 씁니다.' },
]

const details = [
  ['PALM SIZE', '손바닥 크기'],
  ['NO METAL BLADE', '금속 칼날 없는 구조'],
  ['POWDER CUP', '분리형 가루통'],
  ['ANY BAR', '현지에서 산 비누로 교체'],
]

const scenes = ['순례길', '백패킹', '여행', '캠핑']

const faqs = [
  ['어떤 비누를 쓰나요?', '어디서나 파는 일반 고형 비누를 자르지 않고 그대로 넣는 것을 목표로 합니다. 들어가는 최대 크기와 잘 갈리는 비누 종류는 회전형 시제품 시험으로 확정해 알려드리겠습니다.'],
  ['비행기에 가져갈 수 있나요?', '액체가 아닌 고체 비누를 쓰고, 금속 칼날이 없는 구조로 설계하고 있습니다. 실제 반입 여부는 이용하는 공항과 항공사의 보안 안내를 따라 주세요.'],
  ['세척은 어떻게 하나요?', '덮개를 열고 가루통을 빼면 비누가 닿는 곳을 물로 헹굴 수 있도록 설계하고 있습니다. 헹군 뒤에는 완전히 말려서 다시 조립해 주세요. 소재가 확정되면 정확한 세척·건조 방법을 안내드리겠습니다.'],
  ['언제 살 수 있나요?', '지금은 회전형 시제품을 시험하고 있습니다. 크라우드펀딩으로 먼저 선보일 계획이며, 일정이 정해지면 출시 소식을 신청하신 분께 가장 먼저 알려드리겠습니다.'],
  ['대량·협업 문의는?', '숙박·캠핑·기념품 브랜드 협업이나 대량 구매는 go8105@gmail.com으로 보내주세요. 아직 시제품 단계라 가능한 범위부터 함께 이야기하겠습니다.'],
]

function Monogram({ size = 30 }: { size?: number }) {
  return (
    <svg className="monogram" aria-label="HD" width={size * 1.15} height={size} viewBox="0 0 46 40" fill="none">
      <path d="M4 4V36M4 20H24M24 4V36M24 4H29C37.3 4 42 10.7 42 20C42 29.3 37.3 36 29 36H24" stroke="currentColor" strokeWidth="1.5" />
      <path d="M29 20H36M33 17L36 20L33 23" stroke="currentColor" strokeWidth="1.5" strokeLinecap="square" />
    </svg>
  )
}

function LineIcon({ name }: { name: IconName }) {
  const common = {
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 1.5,
    strokeLinecap: 'round' as const,
    strokeLinejoin: 'round' as const,
  }
  return (
    <svg className="line-icon" viewBox="0 0 48 48" aria-hidden="true">
      {name === 'soap' && (
        <>
          <rect x="10" y="16" width="28" height="20" rx="6" {...common} />
          <path d="M16 23c4-3 12-3 16 0M18 29h12" {...common} />
        </>
      )}
      {name === 'bag' && (
        <>
          <path d="M12 18h24l-2 20H14l-2-20Z" {...common} />
          <path d="M18 19v-3a6 6 0 0 1 12 0v3M20 29l3 3 6-7" {...common} />
        </>
      )}
      {name === 'reuse' && (
        <>
          <path d="M18 12h12l5 8M35 20l-1-7M35 20l-7-1M35 29l-6 8h-9M20 37l5 3M20 37l2-7M13 29l-3-9 5-8M10 20l-4-3M10 20l7 1" {...common} />
        </>
      )}
      {name === 'turn' && (
        <>
          <circle cx="24" cy="26" r="11" {...common} />
          <path d="M9 18a17 17 0 0 1 27-6M36 12l1-6M36 12l-6 0M39 34a17 17 0 0 1-27 6M12 40l-1 6M12 40l6 0" {...common} />
        </>
      )}
      {name === 'drawer' && (
        <>
          <path d="M12 11h24v16H12zM16 27v10h24V21h-4M25 32h6" {...common} />
          <path d="M9 32h7M12 29l-3 3 3 3" {...common} />
        </>
      )}
    </svg>
  )
}

// 버전3 외형은 디자인 출원 전이라 그리지 않는다 — 실물 사진·출원 후 교체.
function ProductDrawing() {
  return (
    <div className="product-stage">
      <span className="prototype-badge">회전형 시제품 시험 중</span>
      <div className="hero-mark">
        <LineIcon name="turn" />
        <p>돌리면, 쓸 만큼.</p>
      </div>
    </div>
  )
}

// 그라인딩부 형상은 출원 전이라 공개하지 않는다.
const parts = [
  ['①', '덮개', '열어서 시판 비누를 그대로 넣습니다'],
  ['②', '회전 본체', '돌리면 안에서 비누 표면이 갈립니다'],
  ['③', '분리형 가루통', '쉽게 열리고, 가방 안에서는 잘 빠지지 않게'],
]

function SectionHeading({ eyebrow, children, align = 'left' }: { eyebrow: string; children: ReactNode; align?: 'left' | 'center' }) {
  return (
    <div className={`section-heading ${align === 'center' ? 'center' : ''}`}>
      <span className="eyebrow">{eyebrow}</span>
      <h2>{children}</h2>
    </div>
  )
}

function App() {
  const [openFaq, setOpenFaq] = useState<number | null>(null)

  return (
    <main>
      <header className="topbar">
        <a className="brand-lockup" href="/" aria-label="HYUDO 홈"><Monogram /><span>HYUDO</span></a>
        <a className="maker-link" href="/maker/">만든 사람</a>
      </header>

      <section className="hero shell">
        <div className="hero-visual"><ProductDrawing /></div>
        <div className="hero-copy">
          <span className="eyebrow">PORTABLE GRINDER · SOLID SOAP</span>
          <h1>한줌</h1>
          <p className="hanjum-en">H A N J U M</p>
          <p className="hero-line">비누를, 한 줌만큼.</p>
          <p className="hero-description">돌려서 덜어 쓰는<br />휴대용 비누 그라인더</p>
          <div className="hero-actions">
            <a className="button primary" href="mailto:go8105@gmail.com?subject=%ED%95%9C%EC%A4%8C%20%EC%B6%9C%EC%8B%9C%20%EC%86%8C%EC%8B%9D">출시 소식 받기</a>
            <a className="text-link" href="#how">작동 방식 보기 <span>↓</span></a>
          </div>
        </div>
      </section>

      <section className="section shell situations">
        <SectionHeading eyebrow="FOR EVERYDAY">이럴 때, 한줌</SectionHeading>
        <div className="three-grid">
          {situations.map((item) => (
            <article className="plain-card" key={item.title}>
              <LineIcon name={item.icon} />
              <h3>{item.title}</h3>
              <p>{item.text}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="section how-section" id="how">
        <div className="shell">
          <SectionHeading eyebrow="HOW IT WORKS" align="center">세 번의 간단한 동작</SectionHeading>
          <div className="steps-grid">
            {steps.map((step) => (
              <article className="step" key={step.number}>
                <div className="step-visual"><LineIcon name={step.icon} /></div>
                <div className="step-copy"><span>{step.number}</span><h3>{step.title}</h3><p>{step.text}</p></div>
              </article>
            ))}
          </div>
        </div>
      </section>

      <section className="section inside shell">
        <SectionHeading eyebrow="INSIDE">세 부분으로 된 한줌</SectionHeading>
        <div className="parts-panel exploded-labels">
          {parts.map(([number, title, text]) => (
            <div className="exploded-label" key={number}>
              <span>{number}</span>
              <p><strong>{title}</strong><small>{text}</small></p>
            </div>
          ))}
        </div>
      </section>

      <section className="section details shell">
        <SectionHeading eyebrow="DETAILS">작지만 분명한 쓰임</SectionHeading>
        <div className="detail-grid">
          {details.map(([label, title], index) => (
            <article className="detail-card" key={title}>
              <div className={`detail-image detail-${index + 1}`} aria-label={`${title} 이미지 자리`}>
                <div className="detail-object" />
              </div>
              <span>{label}</span><h3>{title}</h3>
            </article>
          ))}
        </div>
      </section>

      <section className="statement">
        <div className="statement-inner">
          <span>CARRY IT ACROSS</span>
          <p>생각에서 손끝까지.</p>
        </div>
      </section>

      <section className="section scenes shell">
        <SectionHeading eyebrow="WHEREVER YOU GO">어디서든, 내 비누</SectionHeading>
        <div className="scene-scroll">
          {scenes.map((scene, index) => (
            <article className={`scene-card scene-${index + 1}`} key={scene}>
              <div className="scene-placeholder"><span>{String(index + 1).padStart(2, '0')}</span></div>
              <h3>{scene}</h3>
            </article>
          ))}
        </div>
      </section>

      <section className="section info-section">
        <div className="shell info-grid">
          <div>
            <SectionHeading eyebrow="SPECIFICATION">시제품 사양</SectionHeading>
            <dl className="spec-table">
              <div><dt>방식</dt><dd>360° 회전형, 금속 칼날 없음</dd></div>
              <div><dt>구성</dt><dd>덮개·회전 본체·분리형 가루통</dd></div>
              <div><dt>사용 비누</dt><dd>시판 일반 고형 비누(최대 크기 시험 중)</dd></div>
              <div><dt>크기·소재</dt><dd>플라스틱 계열, 시험 후 확정</dd></div>
            </dl>
            <p className="note">시제품 기준, 최종 사양은 바뀔 수 있습니다</p>
          </div>
          <div>
            <SectionHeading eyebrow="MAKING PROCESS">만드는 과정</SectionHeading>
            <div className="timeline">
              {['예비 실험', '목업 버전 1·2', '버전 3 회전형'].map((title, index) => (
                <article key={title}>
                  <div className="timeline-thumb"><span>0{index + 1}</span></div>
                  <p>{title}</p>
                </article>
              ))}
            </div>
            <span className="award-badge">모두의 창업 1라운드 합격</span>
          </div>
        </div>
      </section>

      <section className="section faq shell">
        <SectionHeading eyebrow="FAQ">자주 묻는 질문</SectionHeading>
        <div className="faq-list">
          {faqs.map(([question, answer], index) => {
            const open = openFaq === index
            return (
              <div className="faq-item" key={question}>
                <button type="button" onClick={() => setOpenFaq(open ? null : index)} aria-expanded={open}>
                  <span>{question}</span><i>{open ? '−' : '+'}</i>
                </button>
                {open && <p>{answer}</p>}
              </div>
            )
          })}
        </div>
      </section>

      <section className="final-cta" id="maker">
        <div className="final-cta-inner">
          <span className="eyebrow gold">STAY INFORMED</span>
          <h2>출시 소식을 가장 먼저<br />받아보세요.</h2>
          <a className="button gold-button" href="mailto:go8105@gmail.com?subject=%ED%95%9C%EC%A4%8C%20%EC%B6%9C%EC%8B%9C%20%EC%86%8C%EC%8B%9D">메일로 소식 받기</a>
          <p><a href="/maker/">만든 사람 · www.hyudo.kr/maker</a></p>
        </div>
      </section>

      <footer>
        <Monogram />
        <span>H Y U D O</span>
        <small>© 2026 HYUDO</small>
      </footer>
    </main>
  )
}

export default App
