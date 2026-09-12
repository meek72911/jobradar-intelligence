"use client";
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { HeroBackdrop } from "./ThreeHero";

/* ---------- theme: dark default, toggleable, persisted ---------- */
type Theme = "dark" | "light";
const ThemeCtx = createContext<{ theme: Theme; toggle: () => void }>({ theme: "dark", toggle: () => {} });
const useTheme = () => useContext(ThemeCtx);

/* ---------- scroll reveal ---------- */
export function Reveal({ children, delay = 0 }: { children: ReactNode; delay?: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const [inView, setInView] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ob = new IntersectionObserver(
      ([e]) => { if (e.isIntersecting) { setInView(true); ob.disconnect(); } },
      { threshold: 0.12 }
    );
    ob.observe(el);
    return () => ob.disconnect();
  }, []);
  return (
    <div ref={ref} className={`reveal${inView ? " in" : ""}`} style={{ transitionDelay: `${delay}ms` }}>
      {children}
    </div>
  );
}

/* ---------- inline SVG icon set (local assets, no network) ---------- */
const P = (d: ReactNode, filled = false) => (
  <svg viewBox="0 0 24 24" width="22" height="22" fill={filled ? "currentColor" : "none"}
    stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
    {d}
  </svg>
);
export const I = {
  logo: (
    <svg viewBox="0 0 32 32" width="26" height="26" aria-hidden>
      <path d="M16 3c.8 5.9 3.1 9.5 4.7 11S25.4 17 31.5 18c-6.1.9-9.8 3.1-11.4 4.7S17.9 27.4 16 32.5c-.8-5.9-3.1-9.5-4.7-11S6.6 18 1 17c6.1-.9 9.8-3.1 11.4-4.7S14.6 8.6 16 3z" fill="#4f46e5" />
      <circle cx="23.5" cy="23.5" r="3.4" fill="#818cf8" />
    </svg>
  ),
  bolt: P(<path d="M13 2 3 14h7l-1 8 10-12h-7l1-8z" />, true),
  plane: P(<><path d="M22 2 11 13" /><path d="M22 2 15 22l-4-9-9-4 20-7z" /></>),
  pulse: P(<path d="M22 12h-4l-3 9L9 3l-3 9H2" />),
  shield: P(<><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" /><path d="m9 12 2 2 4-4" /></>),
  brief: P(<><rect x="2" y="7" width="20" height="14" rx="2" /><path d="M16 21V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16" /></>),
  sliders: P(<><path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3" /><path d="M1 14h6M9 8h6M17 16h6" /></>),
  user: P(<><path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2" /><circle cx="12" cy="7" r="4" /></>),
  check: P(<path d="M20 6 9 17l-5-5" />),
  checkCircle: P(<><circle cx="12" cy="12" r="10" /><path d="m9 12 2 2 4-4" /></>),
  arrow: P(<><path d="M5 12h14" /><path d="m13 6 6 6-6 6" /></>),
  play: P(<><circle cx="12" cy="12" r="10" /><path d="m10 8 6 4-6 4V8z" /></>),
  home: P(<><path d="m3 9 9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" /><path d="M9 22V12h6v10" /></>),
  gear: P(<><circle cx="12" cy="12" r="3" /><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M19.1 4.9 17 7M7 17l-2.1 2.1" /></>),
  doc: P(<><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" /><path d="M14 2v6h6M9 13h6M9 17h6" /></>),
};

/* ---------- nav (plan item 48) ---------- */
const NAV = [
  { href: "#features", label: "Product" },
  { href: "#how", label: "How It Works" },
  { href: "#pricing", label: "Pricing" },
  { href: "#faq", label: "Resources" },
];
export function LandingNav() {
  const { theme, toggle } = useTheme();
  return (
    <nav className="jf-nav">
      <a className="jf-brand" href="#top">{I.logo}<span>JobFlow</span></a>
      <div className="jf-links">
        {NAV.map((n) => (
          <a key={n.href} href={n.href}>{n.label}</a>
        ))}
      </div>
      <div className="jf-cta">
        <button
          className="theme-btn"
          onClick={toggle}
          aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
          title={theme === "dark" ? "Light mode" : "Dark mode"}
        >
          {theme === "dark" ? (
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></svg>
          ) : (
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z" /></svg>
          )}
          <span>{theme === "dark" ? "Light" : "Dark"}</span>
        </button>
        <a href="/login" className="signin">Sign in</a>
        <a href="/feed" className="jf-btn">Start Automating {I.arrow}</a>
      </div>
    </nav>
  );
}

/* ---------- hero workflow mockup (plan items 11-14) ---------- */
const PIPE = ["Discover", "Match", "Tailor", "Approve", "Apply", "Track"];
function WorkflowMock() {
  return (
    <div className="mock wf" aria-label="JobFlow opportunity preview">
      <aside className="wf-rail">
        {PIPE.map((s) => (
          <div key={s} className={`wf-step${s === "Approve" ? " on" : ""}`}>
            <span className="wf-dot">{s === "Approve" ? I.shield : null}</span>{s}
          </div>
        ))}
      </aside>
      <div className="mock-main">
        <div className="mock-head">
          <div>
            <strong>Frontend Engineer</strong>
            <p>Acme Technologies · Remote · Posted 3h ago</p>
          </div>
          <span className="wf-score">92% Match</span>
        </div>
        <span className="mock-live"><i />LOW COMPETITION</span>
        <div className="fitbars">
          {[["Skill Fit", 96], ["Experience Fit", 91], ["Location", 100]].map(([label, v]) => (
            <div key={label as string} className="fitbar">
              <span>{label}</span>
              <div className="fittrack"><div className="fitfill" style={{ width: `${v}%` }} /></div>
              <em>{v}%</em>
            </div>
          ))}
        </div>
        <div className="why-box">
          <strong className="mock-title">Why you&apos;re competitive</strong>
          {["React", "TypeScript", "AWS"].map((s) => (
            <p key={s} className="why-line">{I.check}{s}</p>
          ))}
        </div>
        <div className="resume-mini">
          <span>{I.doc}</span>
          <div><strong>Resume</strong><p>3 factual changes · verified</p></div>
        </div>
        <a href="/feed" className="jf-btn big wide">Review Application</a>
      </div>
    </div>
  );
}

export function Hero() {
  return (
    <section className="jf-hero" id="top">
      <HeroBackdrop />
      <div className="jf-hero-left">
        <Reveal>
          <span className="jf-pill"><span className="jf-zap">{I.bolt}</span>Application automation for a smarter tomorrow</span>
        </Reveal>
        <Reveal delay={90}>
          <h1>Apply Smarter.<br />Get Hired <em>Faster.</em></h1>
        </Reveal>
        <Reveal delay={160}>
          <p className="jf-sub">
            JobFlow finds low-competition opportunities, matches them to your real
            experience, tailors your application, and waits for your approval before
            applying.
          </p>
        </Reveal>
        <Reveal delay={230}>
          <div className="row jf-btns">
            <a href="/feed" className="jf-btn big">Start Automating {I.arrow}</a>
            <a href="#how" className="jf-ghost big">{I.play}Watch Demo</a>
          </div>
        </Reveal>
        <Reveal delay={300}>
          <div className="jf-proof">
            {["Mandatory approval", "Facts-only tailoring", "Receipts for every submit"].map((t) => (
              <span key={t} className="proof-chip">{I.check}{t}</span>
            ))}
          </div>
        </Reveal>
      </div>
      <div className="jf-hero-right">
        <Reveal delay={150}>
          <div className="mock-wrap">
            <WorkflowMock />
            <div className="toast">
              <span className="toast-ok">{I.check}</span>
              <div><strong>Approved — ready to submit</strong><p>Frontend Engineer at Acme · you approved</p></div>
              <span className="toast-go">{I.arrow}</span>
            </div>
            <div className="scribble" aria-hidden>
              <svg viewBox="0 0 120 60" width="90" height="46">
                <path d="M8 8 C 40 30, 70 40, 108 44" fill="none" stroke="#101330" strokeWidth="2" strokeLinecap="round" />
                <path d="M96 38 109 44 98 52" fill="none" stroke="#101330" strokeWidth="2" strokeLinecap="round" />
              </svg>
              <p>Less manual work,<br />more interviews.</p>
            </div>
          </div>
        </Reveal>
      </div>
    </section>
  );
}

/* ---------- differentiation (plan items 2-3) ---------- */
const FEATURES = [
  { icon: I.sliders, tint: "violet", t: "Low-competition discovery", d: "Newer, smaller, less-discovered employers — roles where you're applicant #4, not #247." },
  { icon: I.bolt, tint: "green", t: "Competitive matching", d: "Skill, experience, location and freshness scored — with the reasons shown, not hidden." },
  { icon: I.plane, tint: "blue", t: "Factual tailoring", d: "Rewritten for relevance from verified facts. JobFlow cannot invent experience." },
  { icon: I.shield, tint: "pink", t: "Mandatory approval", d: "Every application waits for your explicit sign-off. No auto-submit mode exists." },
  { icon: I.doc, tint: "violet", t: "Application receipts", d: "Timestamp, answers, resume version and attempt history for everything sent." },
  { icon: I.pulse, tint: "green", t: "Outcome tracking", d: "Interviews per 100 applications — the metric that proves the thesis." },
];
export function Features() {
  return (
    <section id="features" className="jf-sec">
      <Reveal><p className="jf-kicker">WHY JOBFLOW</p></Reveal>
      <Reveal delay={70}><h2>Apply where you&apos;re actually competitive.</h2></Reveal>
      <div className="jf-feats six">
        {FEATURES.map((f, i) => (
          <Reveal key={f.t} delay={(i % 3) * 80}>
            <div className={`feat-ic ${f.tint}`}>{f.icon}</div>
            <strong>{f.t}</strong>
            <p>{f.d}</p>
          </Reveal>
        ))}
      </div>
    </section>
  );
}

/* ---------- how it works: the actual 7-step workflow (plan items 56-57) ---------- */
const STEPS = [
  { n: "01", icon: I.sliders, t: "Discover", d: "Find promising opportunities." },
  { n: "02", icon: I.bolt, t: "Match", d: "Identify roles where you're competitive." },
  { n: "03", icon: I.plane, t: "Tailor", d: "Adapt your application using verified facts." },
  { n: "04", icon: I.doc, t: "Review", d: "Inspect resume changes and intended answers." },
  { n: "05", icon: I.shield, t: "Approve", d: "You give final approval." },
  { n: "06", icon: I.checkCircle, t: "Apply", d: "JobFlow handles the repetitive submission process." },
  { n: "07", icon: I.pulse, t: "Track", d: "Track interviews, responses and outcomes." },
];
export function Steps() {
  return (
    <section id="how" className="jf-sec jf-how">
      <div className="jf-how-head">
        <Reveal><p className="jf-kicker">HOW IT WORKS</p></Reveal>
        <Reveal delay={70}><h2>Discover → Approve → Track.</h2></Reveal>
        <Reveal delay={130}><p className="muted">Set up once, and let JobFlow handle the rest.</p></Reveal>
      </div>
      <div className="jf-steps seven">
        {STEPS.map((s, i) => (
          <Reveal key={s.n} delay={i * 70}>
            <div className="step-card">
              <span className="step-ic">{s.icon}</span>
              <div><span className="step-n">{s.n}</span><strong>{s.t}</strong><p>{s.d}</p></div>
            </div>
          </Reveal>
        ))}
      </div>
    </section>
  );
}

/* ---------- factual tailoring example (plan items 33-37) ---------- */
export function FactualTailoring() {
  return (
    <section className="jf-sec">
      <Reveal><p className="jf-kicker">FACTUAL TAILORING</p></Reveal>
      <Reveal delay={70}><h2>Rewritten for relevance. Never invented.</h2></Reveal>
      <Reveal delay={130}>
        <p className="muted" style={{ maxWidth: 640 }}>
          JobFlow can rewrite your resume for relevance, but it cannot invent experience.
          Anything unverifiable is blocked before you ever see it.
        </p>
      </Reveal>
      <div className="fact-grid">
        <Reveal delay={100}>
          <div className="fact-card">
            <span className="fact-tag">Original</span>
            <p>Built APIs using Node.js</p>
          </div>
        </Reveal>
        <Reveal delay={180}>
          <div className="fact-card tailored">
            <span className="fact-tag">Tailored</span>
            <p>Built scalable REST APIs using Node.js</p>
            <span className="verified">{I.check}Verified — based on existing resume facts</span>
          </div>
        </Reveal>
      </div>
    </section>
  );
}

/* ---------- trust (plan items 46-47) ---------- */
const PILLARS = [
  { icon: I.shield, t: "Human approval", d: "Every application requires approval." },
  { icon: I.doc, t: "Facts-only tailoring", d: "No invented experience or qualifications." },
  { icon: I.user, t: "User-confirmed answers", d: "The system suggests; you confirm." },
  { icon: I.checkCircle, t: "Submission receipts", d: "Every submission records timestamp, answers, resume version and attempt history." },
];
export function Trust() {
  return (
    <section className="jf-sec">
      <Reveal><p className="jf-kicker">TRUST</p></Reveal>
      <Reveal delay={70}><h2>Automation without losing control.</h2></Reveal>
      <div className="trust-grid">
        {PILLARS.map((p, i) => (
          <Reveal key={p.t} delay={i * 80}>
            <div className="trust-card">
              <span className="step-ic">{p.icon}</span>
              <strong>{p.t}</strong>
              <p>{p.d}</p>
            </div>
          </Reveal>
        ))}
      </div>
    </section>
  );
}

/* ---------- verified project metrics (plan item 55 — no fiction) ---------- */
const PROOF = [
  ["26", "API routes"],
  ["124", "pytest tests"],
  ["89%", "test coverage"],
  ["4/4", "Chromium adapter E2E"],
  ["0", "fabrication tolerance"],
];
export function MetricsStrip() {
  return (
    <section className="jf-sec">
      <div className="proof-strip">
        {PROOF.map(([v, l]) => (
          <div key={l}><strong>{v}</strong><span>{l}</span></div>
        ))}
      </div>
      <p className="muted small" style={{ marginTop: 8 }}>Verified in CI on every push. Outcome metrics (interviews per 100) publish after the 50-application validation sprint.</p>
    </section>
  );
}

/* ---------- pricing (private beta: free, per PRD no-billing rule) ---------- */
export function Pricing() {
  return (
    <section id="pricing" className="jf-sec">
      <Reveal><p className="jf-kicker">PRICING</p></Reveal>
      <Reveal delay={70}><h2>Free while in private beta.</h2></Reveal>
      <Reveal delay={130}>
        <p className="muted">No plans, no billing — the core loop has to earn it first.</p>
      </Reveal>
      <div className="jf-price-grid">
        <Reveal delay={100}>
          <div className="price-card hot">
            <span className="price-tag">Private Beta</span>
            <div className="price">$0<span>/forever-ish</span></div>
            {["Unlimited sourcing + discovery", "Factual resume tailoring", "Mandatory approval gate", "Receipt-grade tracker"].map((f) => (
              <p key={f} className="price-f">{I.check}{f}</p>
            ))}
            <a href="/feed" className="jf-btn big">Get Started Free</a>
          </div>
        </Reveal>
        <Reveal delay={180}>
          <div className="price-card">
            <span className="price-tag ghost">Team · later</span>
            <div className="price">TBD</div>
            <p className="muted">Invite-only seats arrive in Phase 5 — isolated profiles, shared discovery.</p>
            <a href="#faq" className="jf-ghost big">Read the FAQ</a>
          </div>
        </Reveal>
      </div>
    </section>
  );
}

/* ---------- faq ---------- */
const FAQS = [
  { q: "Does it apply without asking me?", a: "Never. The approval gate is mandatory — every submission needs your explicit Approve. There is no auto-submit mode." },
  { q: "Will it make up experience on my resume?", a: "No. Factual tailoring is constrained to verified facts in your source resume. Anything unverifiable is blocked before review." },
  { q: "Which job sites does it cover?", a: "Greenhouse, Lever and Ashby discovery live today with submit adapters built for all four including Workday — now in validation. No job-board scraping — career pages and ATS APIs only." },
  { q: "Can I invite teammates later?", a: "Yes — the schema is user_id-scoped from day one with row-level isolation. Discovery data is shared; profiles, matches, and history stay private per user." },
];
export function Faq() {
  return (
    <section id="faq" className="jf-sec">
      <Reveal><p className="jf-kicker">RESOURCES · FAQ</p></Reveal>
      <Reveal delay={70}><h2>Questions, answered.</h2></Reveal>
      <div className="jf-faq">
        {FAQS.map((f) => (
          <Reveal key={f.q}>
            <details><summary>{f.q}</summary><p>{f.a}</p></details>
          </Reveal>
        ))}
      </div>
    </section>
  );
}

export function FinalCta() {
  return (
    <section className="jf-final">
      <Reveal>
        <h2>Stop Applying Everywhere.<br />Apply Where You Actually Fit.</h2>
        <p>Discover low-competition opportunities. Tailor without inventing facts. Review everything. Approve once.</p>
        <div className="row jf-btns"><a href="/feed" className="jf-btn big">Start Automating {I.arrow}</a></div>
      </Reveal>
    </section>
  );
}

export function LandingFooter() {
  return (
    <footer className="jf-foot">
      <a className="jf-brand" href="#top">{I.logo}<span>JobFlow</span></a>
      <span className="muted">Apply where you&apos;re actually competitive · approval-gated</span>
      <span className="jf-foot-links"><a href="/feed">App</a><a href="/tracker">Tracker</a><a href="/settings">Settings</a></span>
    </footer>
  );
}

/* ---------- theme shell: dark default, light on toggle (persisted) ---------- */
export function LandingShell({ children }: { children: ReactNode }) {
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  useEffect(() => {
    try {
      const saved = window.localStorage.getItem("jf-theme");
      if (saved === "light" || saved === "dark") setTheme(saved);
    } catch {
      /* private mode: stay dark */
    }
  }, []);
  const toggle = () => {
    setTheme((t) => {
      const n = t === "dark" ? "light" : "dark";
      try {
        window.localStorage.setItem("jf-theme", n);
      } catch {
        /* ignore */
      }
      return n;
    });
  };
  return (
    <ThemeCtx.Provider value={{ theme, toggle }}>
      <div className={`landing ${theme}`}>
        <DynamicIsland />
        {children}
      </div>
    </ThemeCtx.Provider>
  );
}

/* ---------- Dynamic Island: live activity pill, expands to approvals ---------- */
const ISLAND_MSGS = [
  "92% match found · LOW COMPETITION",
  "Resume tailored · 3 facts verified",
  "2 approvals waiting for you",
  "Receipt logged · Frontend Eng @ Acme",
];

const ISLAND_QUEUE = [
  { t: "Frontend Engineer @ Acme", s: "92% · resume ready · answers ready" },
  { t: "AI Engineer @ Stealth YC", s: "87% · resume ready · answers ready" },
];

export function DynamicIsland() {
  const [open, setOpen] = useState(false);
  const [idx, setIdx] = useState(0);
  useEffect(() => {
    if (open) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const id = window.setInterval(() => setIdx((i) => (i + 1) % ISLAND_MSGS.length), 4000);
    return () => window.clearInterval(id);
  }, [open ]);
  return (
    <div className={`island${open ? " open" : ""}`} role="status" aria-live="polite">
      <button className="island-pill" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        <span className="livedot" />
        <span key={idx} className="island-msg">{ISLAND_MSGS[idx]}</span>
        <span className="island-caret">{open ? "▾" : "▸"}</span>
      </button>
      {open && (
        <div className="island-tray">
          {ISLAND_QUEUE.map((q) => (
            <div key={q.t} className="island-row">
              <div><strong>{q.t}</strong><p>{q.s}</p></div>
            </div>
          ))}
          <a href="/approvals" className="jf-btn big wide">Open approvals →</a>
          <p className="island-note">Nothing submits until you approve.</p>
        </div>
      )}
    </div>
  );
}
