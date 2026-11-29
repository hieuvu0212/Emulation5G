# Emu5G — Design System (`DESIGN.md`)

## Visual World: Precision RF Lab (Keysight / Rohde & Schwarz Instrument)
- **Mode:** `Operate` for the Web Studio (`emu5g/web/static/`); `Live Surface` (`scroll-craft` Grammar 2.3) for the public Web Showcase (`site/`).
- **Default Theme:** Deep Instrument Dark (`[data-theme="dark"]`, default) inspired by calibrated RF spectrum analyzers and protocol probes, paired with a high-contrast Swiss Lab Light mode (`[data-theme="light"]`) for long-form reading and thesis screenshots.
- **No AI Tropes:** Zero violet-to-blue gradients, zero neon outer glow halos, zero emoji icons, zero nested cards, zero decorative glassmorphism, zero em-dashes in UI copy.

## Color Tokens

### Dark Instrument (Default)
- `--bg-app`: `#0B0F14` (calibrated off-black slate, never `#000000`)
- `--bg-surface`: `#111720` (primary instrument bezel)
- `--bg-elevated`: `#17202C` (interactive panels, inputs, floating HUDs)
- `--bg-subtle`: `#0E141C` (recessed code/hex wells, canvas ground)
- `--border-color`: `#223042` (1px hairline structural dividers)
- `--border-strong`: `#32455D` (interactive control outlines)
- `--text-primary`: `#E6EDF5` (high-contrast cool ink, >13:1 on surface)
- `--text-secondary`: `#A3B4C8` (tinted slate secondary ink, >7:1)
- `--text-muted`: `#72859C` (labels, units, >4.5:1)
- `--accent`: `#38BDF8` (calibrated signal cyan-blue, primary actions & active indicators)
- `--accent-ink`: `#06131E` (text on accent fill)
- `--success`: `#34D399` (RRC_CONNECTED / PASS / strong RSRP)
- `--warning`: `#FBBF24` (RRC_INACTIVE / Pause / medium RSRP)
- `--danger`: `#F87171` (RLF / Reject / weak RSRP)

### Swiss Lab Light (`[data-theme="light"]`)
- `--bg-app`: `#EEF2F6`
- `--bg-surface`: `#FFFFFF`
- `--bg-elevated`: `#F8FAFC`
- `--bg-subtle`: `#F1F5F9`
- `--border-color`: `#D5DEE8`
- `--border-strong`: `#B6C4D4`
- `--text-primary`: `#0F172A`
- `--text-secondary`: `#334155`
- `--text-muted`: `#52657A`
- `--accent`: `#1D4ED8`
- `--accent-ink`: `#FFFFFF`

### Authentic 3GPP Interface Palette (Semantic Signaling Only)
- **Uu (Air / NR-RRC / LTE-RRC):** `#C084FC` (dark) / `#7E22CE` (light)
- **N2 / S1-MME / Xn / X2 (Control Plane):** `#38BDF8` (dark) / `#0369A1` (light)
- **SBI / Diameter (HTTP2/JSON Core):** `#34D399` (dark) / `#047857` (light)
- **N3 / N4 / S1-U / GTP / PFCP (User & Session Plane):** `#FB923C` (dark) / `#C2410C` (light)

## Typography
- **Operate Surface (Offline-locked):** Clean system geometric sans (`"Segoe UI Variable", "Segoe UI", -apple-system, BlinkMacSystemFont, Roboto, sans-serif`) for controls/labels; precision monospace (`"JetBrains Mono", "Cascadia Code", Consolas, monospace`) exclusively for coordinates, RSRP dBm, hex dumps, ASN.1 trees, IPs, and timestamps with `font-variant-numeric: tabular-nums`.
- **Scale:** Fixed tight rem scale (`11px` telemetry meta, `12px` dense controls, `13px` body, `14px` panel titles, `16px` studio title).
- **Iconography:** Custom inline SVG icons with uniform `1.5px` stroke width, `round` linecaps/joins, `14px–16px` optical grid. Zero Unicode emoji.

## Motion & Browser Surfaces
- Transitions restricted to `transform`, `opacity`, `background-color`, `border-color`, `color` at `120–180ms` with `cubic-bezier(0.23, 1, 0.32, 1)`.
- Explicit `:focus-visible` ring (`2px solid var(--accent)`, `2px` offset), themed `::selection`, `caret-color`, custom slim scrollbars, and `prefers-reduced-motion` support.
