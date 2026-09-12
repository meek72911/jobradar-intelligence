# DESIGN.md — Job Agent Dashboard brand contract
Source: OpenDesign workflow (open-design.ai). Every UI change must obey this file.
Active system: `job-agent` (dark, dense, Linear-like). One accent, two typefaces max.

## Tokens (source of truth — mirrors `design/tokens.json`)
--bg: #0b0d12 (page) · --surface: #14171f (cards) · --surface-2: #1a1f2b (hover/raised)
--text: #e8eaf0 · --muted: #9aa0b2 · --faint: #6b7280
--accent: #10b981 (emerald — low-competition / success ONLY) · --warn: #f59e0b · --danger: #ef4444
--border: #2a2e3a · --radius: 10px · --radius-sm: 6px
--font: Inter, system-ui, sans-serif · --mono: ui-monospace, SFMono-Regular, Menlo, monospace
--space unit: 4px (gaps 8/12/16/24) · --maxw: 1100px

## Rules (anti-slop)
- No gradients, no floating glass panels, no oversized rounded cards (>12px), no dramatic shadows.
- Accent emerald reserved for: low-competition badge, Approve, success states. Never decorative.
- Max two typefaces (Inter + mono for scores/JSON). No hero cards on data pages.
- Every data view ships 4 states: loading skeleton, empty, error+retry, success.
- Desktop + mobile (360px) verified; sidebar collapses to topbar under 768px.
- Keyboard: A = approve, R = reject on review page. Visible focus rings, AA contrast.

## Surfaces (two variants, one brand)
- **Marketing `/` (dark default, light on toggle):** `LandingShell` owns the theme,
  persisted to localStorage (`jf-theme`). Light variant: bg #f6f7fb, ink #101330,
  indigo #4f46e5, white cards; dark re-skins every surface (nav, hero, mock, cards,
  footer, Three.js fade mask). Hero = HTML/CSS workflow-mockup asset + floating
  toast + hand-note, over the Three.js signal field (indigo lattice + emerald
  hit-sparks converging on a match-beacon; static frame on weak devices). No
  Three.js elsewhere.
- **Dynamic Island:** fixed live pill (rotating status, 4s cadence) expanding to the
  approval queue + CTA. Theme-aware glass in both modes; bottom-docked on mobile;
  still under reduced-motion.
- **App `/feed /review /tracker /settings` (dark, dense):** tokens above, sidebar shell.
- Shared: max two typefaces, 4-state data views, 360px + desktop verified, keyboard A/R on review.

## Components (canonical, in `components/`)
JobCard (title, company, location, seniority, competition badge, match score, reasons) ·
CompetitionBadge (green <0.4 low / amber <0.7 / grey else) · KpiCard (label, value, delta) ·
ResumeDiff (summary + added/removed lists, mono) · ApprovalGate (tailor → diff → Approve/Reject) ·
TrackerBoard (kanban columns Applied→Interviewing→Offer + Rejected/Ghosted) ·
StatusPill · EmptyState · HealthBanner (adapter stale >7d) · ThreeHero (landing only).

## Three.js usage (r186, `three@0.186.0` exact)
- Landing hero ONLY: full-viewport "signal field" (emerald wave lattice + hit nodes,
  mouse parallax, scroll fade). DPR ≤2, `prefers-reduced-motion` renders one static frame.
  Full dispose on unmount (geometry/material/renderer, listeners, rAF).
- Never on data pages (feed/review/tracker) — performance + focus.
