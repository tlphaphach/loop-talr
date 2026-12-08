# LoopTalr Design System (`DESIGN.md`)

> **Brand Anchor**: `references/loop-talr-logo.png` (yellow alien-cat mascot in a `#101028`–`#202048` cosmic-indigo squircle tile with coral-red `#F83848` record/play badges, periwinkle `#6373D9` headset, and white `#FFFFFF` filmstrip).  
> **Theme Mode**: **Warm Cream Light Mode + Exact Logo Accents** — engineered for low-glare, low-vision comfort while preserving 100% brand fidelity to the logo.

---

## 1. Exact Color Tokens

| Role | Token | Hex | Usage |
| --- | --- | --- | --- |
| **Page Canvas** | `--bg-canvas` | `#FFFDF5` | Relaxed, low-glare warm cream background across all screens. |
| **Card Surface** | `--surface-card` | `#FFFFFF` | Elevated project cards, panels, and topbar with `1px solid #EDE1B8` border and soft diffused shadow `0 4px 16px rgba(16, 16, 40, 0.05)`. |
| **Hero / Highlight Surface** | `--surface-hero` | `#FFF7D6` | Warm butter-cream hero banner & active callout cards with `1px solid #F5DC7A`. |
| **Warm Border** | `--border-warm` | `#EDE1B8` | Crisp 1px card, input, and divider borders. |
| **Primary Ink** | `--ink-primary` | `#101028` | Deep space navy from the logo's outer frame. All headings, primary body copy, and button labels (`>15:1` WCAG AAA contrast on `#FFFDF5` & `#FFFFFF`). |
| **Secondary Ink** | `--ink-secondary` | `#202048` | Cosmic indigo from the logo's inner tile. Subheadings and active navigation labels. |
| **Muted Ink** | `--ink-muted` | `#535070` | Secondary captions, metadata labels, and helper text (`≥7:1` contrast). |
| **Brand Sunny Yellow** | `--brand-yellow` | `#FFD820` | Primary CTA buttons (`+ New Project`, `Resume`, `Continue`), active stepper nodes, primary progress highlights. Text on `#FFD820` MUST be `#101028` (bold). |
| **Brand Warm Amber** | `--brand-amber` | `#F8B008` | Hover state for primary buttons, warm accent strokes, and progress bar fills. |
| **Accent Coral-Red** | `--accent-coral` | `#F83848` | Record/Play badge accent, Draft status pill dot/border, recording indicators, and destructive/alert accents. Soft pill background: `#FFE8EA`, pill text: `#B81D2B`. |
| **Accent Periwinkle** | `--accent-periwinkle` | `#6373D9` | Headset periwinkle blue — audio/narrator controls, System Health pill, and Completed/Narrated status badges. Soft pill background: `#EEF0FF`, pill text: `#33419E`. |
| **Logo Tile Frame** | `--logo-tile-dark` | `#101028` → `#202048` | Reserved squircle container background that seamlessly frames `loop-talr-logo.png`. |

---

## 2. Typography & Low-Vision Accessibility

- **Font Family**: `Be Vietnam Pro` for all headlines, body copy, buttons, and labels (full Vietnamese diacritic support).
- **Scale & Weight**:
  - Page / Hero Headline: `28px–32px`, `font-weight: 700`, `#101028`, tight tracking (`-0.01em`).
  - Card Title: `20px`, `font-weight: 700`, `#101028`.
  - Body & Metadata: `≥ 18px` (`18px` base), `line-height: 1.55`, `#101028` or `#535070`.
  - Button Labels: `16px–18px`, `font-weight: 700`, `#101028`.
- **Interactive Targets**:
  - Minimum button height: `48px` (`min-h-[48px]`).
  - Clear `2px` focus ring in `#6373D9` or `#101028` with `2px` offset.

---

## 3. Shape Language & Logo Motifs

- **Squircle Geometry** (echoing the rounded-square app icon):
  - Hero banner: `24px` radius (`rounded-3xl`).
  - Cards & panels: `16px` radius (`rounded-2xl`).
  - Buttons & inputs: `12px` radius (`rounded-xl`).
  - Status & health pills: `9999px` (`rounded-full`).
- **Restrained Logo Motifs**:
  - Subtle 4-point `#FFD820` sparkle or minimal filmstrip perforation strip on hero/timeline edges only—never cluttered.
  - Clean solid surfaces (`#FFFFFF`, `#FFF7D6`, `#FFFDF5`) with subtle `1px` warm borders; no heavy noisy textures.

---

## 4. Strict Logo Slot Rule (Critical)

- **DO NOT draw, invent, or hallucinate a cartoon mascot, robot, cat, or bean character** in Stitch screens.
- Instead, render a **clean squircle app-icon placeholder** using the logo's exact `#101028` → `#202048` deep cosmic-navy background (`rounded-xl` at `40×40px` in the topbar, `rounded-2xl` at `72×72px` in the hero banner) with a minimal geometric `#FFD820` + `#F83848` play-mark emblem inside.
- In production code, this exact squircle slot is swapped 1:1 with `references/loop-talr-logo.png`.

---

## 5. Strict DO NOT Rules

1. **NO lavender or purple background tints**: Never use `#fcf8ff`, `#f6f1ff`, `#eae5ff`, or `#e4dfff` for page backgrounds or cards. Use `#FFFDF5` and `#FFFFFF`.
2. **NO muddy olive/brown primary colors**: Never use `#795900` or `#674c00`. Use `#FFD820` (fill) with `#101028` (ink) and `#F8B008` (hover).
3. **NO sharp `0px–4px` boxy corners** on cards, buttons, or containers.
4. **NO generic AI purple/teal gradients** or cluttered glassmorphism.
5. **NO invented mascot illustrations**: Always use the clean `#101028` squircle logo slot.
