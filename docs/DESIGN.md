# LAC Design System

Chosen direction (ui-ux-pro-max: *server administration dashboard · infrastructure security · developer/education*,
density 8/10): **Swiss minimal, data-dense "operations console"** — in the family of Windows Admin Center,
Cockpit and Portainer. Calm neutral surfaces, one trust-blue accent, color reserved for *meaning*
(status), crisp 1px borders instead of heavy shadows, monospace for anything a user could type into a shell.

Implementation: `lac/static/css/app.css` — every value below is a CSS custom property on
`:root, [data-theme="light"]` / `[data-theme="dark"]`. Components must use tokens, never raw hex.
JS that draws (charts, xterm) reads the same tokens via `getComputedStyle`.

## 1. Principles
1. **Status is meaning, not decoration.** Green/amber/red/violet appear only for state. Never color alone:
   every status also has an icon or text label.
2. **The command is the hero.** GUI-CLI panels (planned / executed / verification / educational) are the
   most distinctive part of LAC and get the strongest visual treatment: dark code surface, clear prompt
   glyphs (`$` user, `#` root via helper, `API` internal API), dashed border for "not executed".
3. **Dense but breathable.** 4px grid, 14px body, compact 32px controls, generous section spacing.
4. **Two equal themes.** Dark is not an inverted light theme: surfaces step up in lightness with elevation.
5. **Keyboard first.** Every interactive element has a visible focus ring; motion respects
   `prefers-reduced-motion`.

## 2. Color

### Neutrals (surfaces, text, borders)
| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | `#f4f6fa` | `#090e18` | app background |
| `--bg-elev` | `#ffffff` | `#101726` | cards, modals, topbar |
| `--bg-sunken` | `#f0f3f7` | `#0c1220` | table headers, inputs groups, wells |
| `--bg-hover` | `#f1f4f9` | `#162034` | row / item hover |
| `--bg-active` | `#e9f0fe` | `#17284a` | selected row |
| `--border` | `#e2e7ef` | `#1e293d` | hairlines |
| `--border-strong` | `#cbd3df` | `#2d3b54` | inputs, outlined buttons |
| `--text` | `#0f172a` | `#e6ebf3` | primary text (16.8:1 / 14.9:1) |
| `--text-2` | `#475569` | `#a9b4c6` | secondary (7.5:1 / 8.4:1) |
| `--text-3` | `#64748b` | `#8492a8` | tertiary, captions (4.8:1 / 5.6:1 — AA) |

### Brand / accent
| Token | Light | Dark |
|---|---|---|
| `--accent` (fills, focus) | `#2563eb` | `#4b8bff` |
| `--accent-hover` | `#1d4ed8` | `#6aa1ff` |
| `--accent-soft` (tints) | `#ecf2ff` | `#13244a` |
| `--accent-text` (links, active labels) | `#1d4ed8` | `#8fb7ff` |
| `--focus-ring` | `rgba(37,99,235,.35)` | `rgba(75,139,255,.45)` |

### Status (text color / soft background) — each has an icon
| Meaning | Token | Light | Dark | Icon |
|---|---|---|---|---|
| Success / active / verified | `--ok` / `--ok-soft` | `#15803d` / `#eafaf0` | `#3fd08a` / `#0e2b1f` | check |
| Warning / confirm / pending rollback | `--warn` / `--warn-soft` | `#b45309` / `#fff6e5` | `#f4b54a` / `#33250c` | alert |
| Danger / failed / destructive | `--err` / `--err-soft` | `#dc2626` / `#fef0f0` | `#f87171` / `#3a1519` | x |
| Info / no change | `--info` / `--info-soft` | `#0e7490` / `#e8f8fb` | `#3cc3ee` / `#0b2a38` | info |
| **Permission required** (needs root helper) | `--perm` / `--perm-soft` | `#6d28d9` / `#f3efff` | `#a78bfa` / `#231a46` | lock |

All status text colors reach ≥4.5:1 on their soft background and on `--bg-elev`.

### Sidebar (same dark navy in both themes — product chrome)
`--side-bg #0b1324` (dark `#070b14`), `--side-text #b4bfd2`, `--side-text-active #fff`,
`--side-hover #152038`, `--side-active #1c2c4d`, `--side-section #7d8aa3`, indicator `--accent`.

### Code / terminal surfaces
`--code-bg #0b1220` (dark `#060a12`), `--code-text #dbe4f0`, `--code-muted #8a9ab3`,
`--code-accent #7dd3fc` (`$`/`#` prompt), `--code-api #c4b5fd` (internal API), `--code-err #fca5a5`,
`--code-hl #fbbf24` (highlighted lines, e.g. UFW chains in `nft list ruleset`), `--term-bg`, `--term-fg`,
`--term-cursor`, `--term-sel` for xterm.js.

### Charts
Series order: `--chart-1` blue `#2563eb`/`#4b8bff`, `--chart-2` teal `#0d9488`/`#2dd4bf`,
`--chart-3` amber `#d97706`/`#f4b54a`, `--chart-4` violet `#7c3aed`/`#a78bfa`.
Grid `--chart-grid` (very low contrast), axis labels `--text-3`. Lines 2px (sparklines 1.5px), rounded
joins, area fill = series color fading 22% → 0%. Hover: vertical crosshair + tooltip card (`--bg-elev`,
`--border`). Legends always present for multi-series charts (color + text).

## 3. Typography
Local fonts only (CSP is `self`, the tool must work offline):
`--font-sans: "Inter", "Pretendard Variable", "Pretendard", "Noto Sans KR", "Noto Sans CJK KR", system-ui, -apple-system, "Segoe UI", Ubuntu, sans-serif`
`--font-mono: "JetBrains Mono", "D2Coding", "Cascadia Code", "Ubuntu Mono", ui-monospace, Menlo, monospace`

| Role | Size / weight / line-height |
|---|---|
| Page title (h1) | 22px / 650 / 1.25, letter-spacing −0.2px |
| Card title (h3) | 14px / 600 |
| Body | 14px / 400 / 1.5 (dense admin standard; never below 12px) |
| Secondary / table | 13px |
| Caption, badges, table headers | 12px / 500–600 |
| Section label (uppercase) | 11px / 650, letter-spacing .7px |
| Stat value | 28px / 650, tabular numbers |
| Code | 12.5px mono, 1.55 |

Numbers in tables, stats and charts use `font-variant-numeric: tabular-nums`.

## 4. Space, radius, elevation, motion
- **Spacing (4px grid):** 4 · 8 · 12 · 16 · 20 · 24 · 32. Page padding 24/28px desktop, 14px narrow.
  Card padding 16px; card header 12×16px; gaps between cards 16px.
- **Radius:** `--radius-sm 6px` (inputs, buttons, chips-in-inputs), `--radius 10px` (cards, panels),
  `--radius-lg 14px` (modals, drawers), pills `999px` (badges, chips).
- **Elevation:** prefer borders. `--shadow-1` (cards: barely there), `--shadow-2` (dropdown/toast),
  `--shadow-3` (modal/drawer). Dark theme uses darker, tighter shadows plus borders.
- **Motion:** `--ease: cubic-bezier(.2,.8,.2,1)`; micro 120ms (hover, press), enter 180ms (modal,
  drawer, toast), exit faster than enter. Animate only opacity/transform. `prefers-reduced-motion: reduce`
  disables all animation and transitions.

## 5. Layout
- App grid: sidebar 252px (collapsible to a 64px icon rail on desktop, persisted in `localStorage`
  `lac.nav`), topbar 56px, scrolling main area.
- ≤ 860px: sidebar becomes an off-canvas drawer with a backdrop; closes on navigation, backdrop click
  and Esc. Grids collapse to one column; tables scroll horizontally inside their card.
- Breakpoints: 1200 (4→2 columns, side panels stack), 980 (3→2, action dialog single column), 860 (mobile).

## 6. Components
| Component | Rules |
|---|---|
| **Buttons** | 32px (sm 28px). Primary = accent fill; default = outlined neutral; ghost = no border; `danger` = red text, solid red only when a retype guard is satisfied; icon-only buttons always have `title`/`aria-label`. Pressed state translates 0.5px. Disabled 50% opacity, `not-allowed`. |
| **Inputs** | 34px, 1px `--border-strong`, focus = accent border + 3px `--focus-ring`. Labels always visible above (never placeholder-only); help text below in `--text-3`; error text below in `--err`. |
| **Cards** | `--bg-elev`, 1px border, `--radius`, `--shadow-1`. Header: title with 16px icon in `--text-3`, actions right. |
| **Stat tile** | label (12px, icon), value 28px tabular, foot caption, sparkline bottom-right in series color. |
| **Tables** | sticky header in `--bg-sunken`, 12px semibold `--text-2` headers, 13px rows, row hover `--bg-hover`, selected `--bg-active` with accent left bar, numeric columns right-aligned tabular. Toolbar (search, filters) above; footer with counts below. |
| **Badges / chips** | pill, 12px semibold, soft background + status text color; dot variant for live state. Chips for group membership (primary = accent tint). |
| **Tabs** | underline tabs, 2px accent indicator, icon + label. |
| **Modal** | `--radius-lg`, `--shadow-3`, max-width 640/960; header, scrollable body, footer on `--bg-sunken`. Backdrop blur 3px. Esc closes; focus moves to first field. |
| **Drawer** | right side, 560px, same header/body/footer structure as modal. |
| **Toast** | bottom-right stack, icon + title + message, 3px left status bar, auto-dismiss 4s. |
| **Result banner** | soft status background + 40px icon disc + title "Action — status" + message + meta (duration · audit # · via helper). |
| **GUI-CLI panel** | `.cli-panel` well with uppercase section labels. `.cmd` = dark code line with prompt glyph and copy button; `.cmd.api` violet-tinted with `API` prompt; `.cmd.edu` dashed outline = educational, not executed. Executed steps (`.step`) show exit-code badge, privilege badge, stdin note, collapsible output. Verification list (`.check`) uses round status icons. |
| **Guards** | `warn`/`confirm` amber callout, `retype`/`deny` red callout; confirm adds a checkbox, retype an input. |
| **Empty state** | 48px icon in a soft circle, one line of text, optional hint. |
| **Loading** | spinner + text centered; keep layout height to avoid shift. |
| **Error page** | card with alert icon, message and the stack in a plain code well. |
| **Sidebar** | section labels uppercase 11px, item 36px tall, active = `--side-active` + 3px accent indicator; numbers right-aligned. |
| **Topbar** | host + OS, helper status badge (green ready / violet "permission required"), CLI history, language, theme, sign out. |
| **Terminal** | dark card with title bar (user@host, status badge, close), xterm themed from `--term-*`. |

## 7. Accessibility checklist
- Text contrast ≥ 4.5:1 (captions included); large text/icons ≥ 3:1.
- Focus: `:focus-visible` ring on every interactive element (buttons, links, inputs, tabs, nav, rows with
  actions); never `outline: none` without a replacement.
- Icons that carry meaning have adjacent text or `title`; decorative SVGs are `aria-hidden`.
- Hit targets ≥ 28px in dense tables, ≥ 32px elsewhere.
- Status never by color alone (icon/text + color).
- `prefers-reduced-motion` honored; no auto-playing motion except live charts (data, not decoration).

## 8. Do / Don't
- Do use tokens; add a new token (both themes) before introducing a new color.
- Do keep all visible text in i18n (`t()` / `addStrings`), both ko and en.
- Don't use emoji as icons; use the inline SVG set in `ui.js`.
- Don't use gradients or glow except the logo mark and the login backdrop.
- Don't hide the executed command behind a click: the GUI-CLI link is the product's core value.
