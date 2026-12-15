import { useState, type FormEvent, type ReactNode } from 'react'

// HYUDO-05: Figma Make 시안(Next.js + Payload)을 정적 Vite 페이지로 옮겼다.
const CONTACT = 'go8105@gmail.com'

type Category = 'All' | 'Software' | 'Object' | 'Archive'
type Interest = 'hanjum' | 'studio-news'

function Monogram() {
  return (
    <svg className="monogram" viewBox="0 0 46 30" aria-hidden="true">
      <path d="M2 4v22M2 15h15M17 4v22" />
      <path d="M25 4h6.5C39.2 4 44 8.2 44 15s-4.8 11-12.5 11H25V4Z" />
      <path className="monogram-arrow" d="m36 2 8 8-8 8M44 10H29" />
    </svg>
  )
}

function Arrow() {
  return (
    <svg aria-hidden="true" viewBox="0 0 18 18">
      <path d="M3 9h11M10 5l4 4-4 4" />
    </svg>
  )
}

const subjects: Record<Interest, string> = {
  hanjum: '한줌 출시 알림 신청',
  'studio-news': '휴도 새 소식 구독 신청',
}

// shortcut: 저장 서버가 없어 메일 앱으로 보낸다, 신청 수집 API(STRATEGY-01 H-01)가 생기면 교체.
function NewsletterForm({ interest, buttonLabel, className = '' }: { interest: Interest; buttonLabel: string; className?: string }) {
  const [message, setMessage] = useState('')

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const email = String(new FormData(event.currentTarget).get('email') ?? '').trim()
    const body = `받을 이메일: ${email}`
    window.location.href = `mailto:${CONTACT}?subject=${encodeURIComponent(subjects[interest])}&body=${encodeURIComponent(body)}`
    setMessage('메일 앱이 열리면 그대로 보내 주세요.')
  }

  return (
    <form className={`subscribe-form ${className}`} onSubmit={submit}>
      <div className="subscribe-row">
        <input aria-label="이메일 주소" autoComplete="email" name="email" placeholder="이메일 주소" required type="email" maxLength={254} />
        <button type="submit">{buttonLabel}</button>
      </div>
      <div aria-live="polite" className={`form-message ${message ? 'success' : ''}`} role="status">
        {message}
      </div>
    </form>
  )
}

function FactoryThumbnail() {
  return (
    <div className="factory-thumb">
      <div className="factory-window">
        <div className="factory-bar">
          <span><i /> FACTORY STUDIO</span>
          <span>WORKSPACE · 01</span>
        </div>
        <div className="factory-body">
          <div className="factory-intro">
            <span>GOOD MORNING</span>
            <strong>오늘의 현장을 한눈에.</strong>
          </div>
          <div className="module-list">
            {[['MES', '생산'], ['FEMS', '에너지'], ['WMS', '물류'], ['QMS', '품질']].map(([name, label], index) => (
              <div className="factory-module" key={name}>
                <span className={`module-symbol symbol-${index + 1}`}>{name.slice(0, 1)}</span>
                <strong>{name}</strong>
                <small>{label}</small>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}

function Stripes({ count }: { count: number }) {
  return <>{Array.from({ length: count }, (_, index) => <i key={index} />)}</>
}

function HanjumThumbnail() {
  return (
    <div className="hanjum-thumb">
      <span className="thumb-caption">PALM-SIZED · SOLID SOAP</span>
      <div className="product-ring ring-outer" />
      <div className="product-ring ring-inner" />
      <div className="grinder">
        <div className="grinder-cap"><Stripes count={9} /></div>
        <div className="grinder-label">한줌</div>
        <div className="grinder-body"><Stripes count={11} /></div>
        <div className="grinder-bottom" />
      </div>
    </div>
  )
}

function BookThumbnail() {
  return (
    <div className="book-thumb">
      <div className="book-cover">
        <span>길의 시작은{' '}<br />정해져 있지 않다</span>
        <strong>0<span>km</span></strong>
        <small>HOYA</small>
      </div>
      <div className="reader-note">
        <span>READER&apos;S LINE · 027</span>
        <div>“도착보다 중요한 건,{' '}<br />걷기 시작한 마음이었다.”</div>
        <small>『0km』를 읽고 · 김○○</small>
      </div>
    </div>
  )
}

type Action = { label: string; href: string }
type CollectionItem = {
  title: string
  englishName: string
  category: Exclude<Category, 'All'>
  stage: '구상' | '시제품' | '검증 중' | '출간'
  description: string
  primaryAction: Action
  secondaryAction?: Action
  thumbnail: ReactNode
}

const collectionItems: CollectionItem[] = [
  {
    title: 'Factory Studio',
    englishName: 'MANUFACTURING OS',
    category: 'Software',
    stage: '시제품',
    description: '제조 현장의 MES·FEMS·WMS·QMS를 하나로 묶은 통합 운영 워크스페이스. 휴도가 사업을 시작하면 직접 쓸 도구입니다.',
    primaryAction: { label: '데모 보기', href: 'https://eip.hyudo.kr' },
    thumbnail: <FactoryThumbnail />,
  },
  {
    title: '한줌',
    englishName: 'HANJUM',
    category: 'Object',
    stage: '검증 중',
    description: '바다, 산, 캠핑, 여행까지. 필요한 만큼 덜어 쓰는 손안의 휴대용 고체 비누 그라인더입니다.',
    primaryAction: { label: '제품 보기', href: '/hanjum/' },
    secondaryAction: { label: '출시 알림 받기', href: '#now-building' },
    thumbnail: <HanjumThumbnail />,
  },
  {
    title: '한줄 · 『0km』 독자 후기',
    englishName: 'READERS’ ARCHIVE',
    category: 'Archive',
    stage: '출간',
    description: '포르투갈 해안길 까미노를 걸으며 쓴 책 『0km』. 독자들이 남긴 한 줄을 모읍니다.',
    // 후기 페이지(/0km)는 아직 없다 — 생기면 '후기 읽기'를 되살린다.
    primaryAction: { label: '책 구매하기', href: 'https://search.shopping.naver.com/search/all?query=0km' },
    thumbnail: <BookThumbnail />,
  },
]

function ActionLink({ action }: { action: Action }) {
  const external = action.href.startsWith('http')
  return (
    <a href={action.href} {...(external ? { target: '_blank', rel: 'noopener noreferrer' } : {})}>
      {action.label} <Arrow />
    </a>
  )
}

function CollectionGrid() {
  const [active, setActive] = useState<Category>('All')
  const filtered = active === 'All' ? collectionItems : collectionItems.filter((item) => item.category === active)

  return (
    <>
      <div className="filter-tabs" role="tablist" aria-label="컬렉션 필터">
        {(['All', 'Software', 'Object', 'Archive'] as Category[]).map((category) => (
          <button aria-selected={active === category} className={active === category ? 'active' : ''} key={category} onClick={() => setActive(category)} role="tab" type="button">
            {category}
          </button>
        ))}
      </div>
      <div className="collection-grid">
        {filtered.map((item) => (
          <article className="collection-card" key={item.title}>
            <div className="card-thumb">
              <span className={`stage-badge stage-${item.stage.replace(' ', '-')}`}>{item.stage}</span>
              {item.thumbnail}
            </div>
            <div className="card-body">
              <div className="card-kicker"><span>{item.category}</span><i /><span>{item.englishName}</span></div>
              <div className="card-title" role="heading" aria-level={3}>{item.title}</div>
              <p>{item.description}</p>
              <div className="card-actions">
                <ActionLink action={item.primaryAction} />
                {item.secondaryAction && <ActionLink action={item.secondaryAction} />}
              </div>
            </div>
          </article>
        ))}
        {active === 'All' && (
          <article className="collection-card next-card">
            <div className="next-top">
              <span className="stage-badge">구상</span>
              <span className="next-number">04 · NEXT</span>
            </div>
            <div className="next-content">
              <span className="next-plus">＋</span>
              <div className="card-title" role="heading" aria-level={3}>다음 것을{' '}<br />준비하고 있습니다</div>
              <p>새로운 생각이 쓰임에 가까워질 때, 이곳에 가장 먼저 기록합니다.</p>
              <NewsletterForm buttonLabel="새 소식 받기" interest="studio-news" />
            </div>
          </article>
        )}
      </div>
    </>
  )
}

const processSteps = [
  { index: '01', title: '구상', english: 'IDEATE', description: '작은 불편과 가능성에서 시작합니다.', items: ['NEXT PROJECT'] },
  { index: '02', title: '시제품', english: 'PROTOTYPE', description: '생각을 빠르게 만질 수 있게 만듭니다.', items: ['FACTORY STUDIO'] },
  { index: '03', title: '검증', english: 'VALIDATE', description: '실제 사용자와 쓰임을 확인합니다.', items: ['한줌 · HANJUM'] },
  { index: '04', title: '사업화', english: 'CARRY ACROSS', description: '검증된 것을 오래가는 사업으로 키웁니다.', items: ['『0km』 · PUBLISHED'] },
]

export default function App() {
  return (
    <div className="site-shell">
      <header className="topbar">
        <a className="brand-lockup" href="#top" aria-label="HYUDO 홈">
          <Monogram />
          <span>H Y U D O</span>
        </a>
        <nav aria-label="주요 메뉴">
          <a href="#collection">Collection</a>
          <a href="#how-we-work">How we work</a>
          <a href="#about">About</a>
          <a href="#contact">Contact</a>
        </nav>
      </header>

      <main id="top">
        <section className="hero">
          <div className="hero-frame">
            <div className="hero-meta">
              <span>MULTIDISCIPLINARY MAKER STUDIO</span>
              <span>C A R R Y &nbsp; I T &nbsp; A C R O S S</span>
            </div>
            <div className="hero-content">
              <div className="hero-eyebrow">
                <span>携</span><i /><span>渡</span><small>이끌 휴 · 건널 도</small>
              </div>
              <h1 className="hero-title">생각에서{' '}<br />손끝까지<span>.</span></h1>
              <p>
                제조 소프트웨어, 손에 쥐는 물건, 읽고 남긴 기록.
                {' '}<br />
                휴도는 생각을 쓰임까지 건네는 메이커 스튜디오입니다.
              </p>
              <div className="hero-actions">
                <a className="button-primary" href="#now-building">한줌 출시 알림 받기</a>
                <a className="hero-link" href="#collection">컬렉션 둘러보기 <span>↓</span></a>
              </div>
            </div>
            <div className="hero-bottom">
              <span>SEOUL · EST. 2024</span>
              <span>THINK · MAKE · VALIDATE · GROW</span>
            </div>
            <div className="hero-hanja" aria-hidden="true">携渡</div>
          </div>
        </section>

        <section className="now-building page-section" id="now-building">
          <div className="section-intro">
            <div>
              <span className="section-label"><i /> NOW BUILDING · 01</span>
              <h2 className="section-title">지금 만들고 있는 것</h2>
            </div>
            <p>아이디어를 세상에 건네기 전,{' '}<br />가장 가까이에서 검증하고 있습니다.</p>
          </div>
          <article className="building-card">
            <div className="building-visual">
              <span className="stage-badge stage-검증-중">검증 중</span>
              <div className="building-orbit orbit-a" />
              <div className="building-orbit orbit-b" />
              <div className="building-grinder">
                <div className="building-cap"><Stripes count={11} /></div>
                <div className="building-band"><span>한줌</span><small>HANJUM</small></div>
                <div className="building-body"><Stripes count={13} /></div>
                <div className="building-base" />
              </div>
              <span className="visual-note note-one">01 · TWIST</span>
              <span className="visual-note note-two">02 · GRIND</span>
              <span className="visual-note note-three">03 · USE</span>
            </div>
            <div className="building-copy">
              <div className="building-index">OBJECT · HARDWARE / 001</div>
              <h3 className="building-title">한줌 <small>HANJUM</small></h3>
              <p>바다, 산, 캠핑, 여행까지 — 손안에 쏙 들어오는 휴대용 그라인더. 지금 시제품을 다듬고 있습니다.</p>
              <NewsletterForm buttonLabel="출시 알림 받기" interest="hanjum" />
              <small className="form-note">펀딩 오픈 시 가장 먼저 알려드립니다.</small>
            </div>
          </article>
        </section>

        <section className="collection page-section" id="collection">
          <div className="section-intro collection-heading">
            <div>
              <span className="section-label"><i /> COLLECTION · 02</span>
              <h2 className="section-title">만들고, 검증하고,{' '}<br />건네온 것들</h2>
            </div>
            <p>산업의 경계보다 실행의 밀도를 봅니다.{' '}<br />데이터만 더해 계속 확장되는 휴도의 컬렉션입니다.</p>
          </div>
          <CollectionGrid />
        </section>

        <section className="process" id="how-we-work">
          <div className="process-inner">
            <div className="process-mark">
              <span>HOW WE WORK · 03</span>
              <div>携 渡</div>
              <p>이끌 휴 · 건널 도</p>
            </div>
            <div className="process-content">
              <span className="section-label light"><i /> OUR WAY</span>
              <h2 className="process-title">생각을 이끌어,{' '}<br />쓰임의 건너편까지.</h2>
              <div className="process-flow">
                {processSteps.map((step, index) => (
                  <div className="process-step" key={step.title}>
                    <div className="step-top">
                      <span>{step.index}</span>
                      {index < processSteps.length - 1 && <i />}
                    </div>
                    <small>{step.english}</small>
                    <h3>{step.title}</h3>
                    <p>{step.description}</p>
                    <div className="step-tags">{step.items.map((item) => <span key={item}>{item}</span>)}</div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </section>

        <section className="about page-section" id="about">
          <div className="about-index">
            <span>ABOUT · 04</span>
            <div>만든 사람</div>
          </div>
          <div className="about-copy">
            <span className="section-label"><i /> THE MAKER BEHIND HYUDO</span>
            <h2 className="about-title">현장을 이해하고,{' '}<br />문장을 쓰고,{' '}<br />손으로 만듭니다.</h2>
            <p>
              제조 현장의 흐름을 설계해 온 소프트웨어 개발자입니다.
              {' '}<br />
              포르투갈 해안길의 기록을 담은 『0km』를 출간했고,
              {' '}<br />
              이제는 손에 쥐는 하드웨어 시제품까지 직접 만듭니다.
              {' '}<br />
              휴도는 이 모든 실행을 하나의 브랜드 아래 이어갑니다.
            </p>
            <a className="text-link" href="/maker/">만든 사람 자세히 <Arrow /></a>
            <a className="text-link" href="https://hoyatrace.com" target="_blank" rel="noopener noreferrer">만드는 과정의 기록 — Hoya Trace <Arrow /></a>
          </div>
        </section>
      </main>

      <footer id="contact">
        <div className="footer-grid">
          <div className="footer-brand">
            <Monogram />
            <div>
              <strong>휴도 · H Y U D O</strong>
              <a href="https://www.hyudo.kr">www.hyudo.kr</a>
            </div>
          </div>
          <div className="footer-links">
            <span>COLLECTION</span>
            <a href="https://eip.hyudo.kr">Factory Studio</a>
            <a href="/hanjum/">한줌 · HANJUM</a>
            <a href="#collection">한줄 · 0km</a>
          </div>
          <div className="footer-newsletter">
            <span>NEWSLETTER</span>
            <NewsletterForm buttonLabel="구독하기" className="footer-form" interest="studio-news" />
            <a className="footer-email" href={`mailto:${CONTACT}`}>{CONTACT} <Arrow /></a>
          </div>
        </div>
        <div className="footer-bottom">
          <span>© HYUDO. ALL RIGHTS RESERVED.</span>
          <span>THINK · MAKE · CARRY ACROSS</span>
        </div>
      </footer>
    </div>
  )
}
