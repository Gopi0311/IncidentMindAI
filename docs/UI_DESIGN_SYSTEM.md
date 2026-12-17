# IncidentMind AI – Enterprise UI Design System

## 1. Color Tokens (`frontend/src/index.css`)
- **Canvas (`--bg-canvas`)**: `#060b16` — deep navy primary background with subtle grid overlay (`.agent-grid-bg`).
- **Sidebar (`--bg-sidebar`)**: `#080f1e` — translucent dark navigation rail with subtle `slate-800/80` border.
- **Surface (`--bg-surface`)**: `#0c1527` — primary card and panel surface (`.agent-card`, `.enterprise-panel`).
- **Elevated Surface (`--bg-surface-elevated`)**: `#111d35` — hover, dropdown, and nested containers.
- **Accents**: Sky/Cyan (`#0ea5e9` / `sky-500`) and Blue (`#3b82f6` / `blue-500`) for active navigation, primary CTAs, and focus rings.
- **Semantic Status Colors**:
  - Critical: `red-400` / `red-500/15`
  - High: `orange-400` / `orange-500/15`
  - Medium / Open: `amber-400` / `amber-500/15`
  - Success / Resolved / Verified: `emerald-400` / `emerald-500/15`
  - Investigating / Running: `sky-400` / `blue-500/15`

## 2. Typography & Accessibility
- System sans with `font-feature-settings: "cv02", "cv03", "cv04", "cv11"` and `tabular-nums` on KPI metrics.
- Global `focus-visible` ring (`outline-2 outline-offset-2 outline-sky-400`) across buttons, links, inputs, selects, and textareas.
- Color scheme explicitly declared as `color-scheme: dark`.

## 3. Layout & Navigation (`BaseLayout.tsx`)
- Collapsible desktop sidebar (`lg:w-64` expanded, `lg:w-[74px]` collapsed with icon tooltips) and responsive mobile slide-over drawer.
- Navigation grouped into **Command & Response**, **AI & Memory**, and **Governance**.
- Compact organization switcher with role badge (`admin`, `engineer`, `viewer`) and user sign-out footer.

## 4. Shared Components (`components/ui/Badges.tsx`)
- `SeverityBadge`, `StatusBadge`, `RiskBadge`, `ReachabilityBadge`
- `LoadingState` (accessible `role="status"` + skeleton layout), `ErrorBanner` (with retry), and `EmptyState`.
