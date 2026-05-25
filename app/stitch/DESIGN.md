---
name: Island Modernity
colors:
  surface: '#f8f9fa'
  surface-dim: '#d9dadb'
  surface-bright: '#f8f9fa'
  surface-container-lowest: '#ffffff'
  surface-container-low: '#f3f4f5'
  surface-container: '#edeeef'
  surface-container-high: '#e7e8e9'
  surface-container-highest: '#e1e3e4'
  on-surface: '#191c1d'
  on-surface-variant: '#3d4a3d'
  inverse-surface: '#2e3132'
  inverse-on-surface: '#f0f1f2'
  outline: '#6d7b6c'
  outline-variant: '#bccbb9'
  surface-tint: '#006e2e'
  primary: '#006e2e'
  on-primary: '#ffffff'
  primary-container: '#00b14f'
  on-primary-container: '#003a15'
  inverse-primary: '#52e078'
  secondary: '#575e70'
  on-secondary: '#ffffff'
  secondary-container: '#d9dff5'
  on-secondary-container: '#5c6274'
  tertiary: '#585f6c'
  on-tertiary: '#ffffff'
  tertiary-container: '#939aa9'
  on-tertiary-container: '#2b323e'
  error: '#ba1a1a'
  on-error: '#ffffff'
  error-container: '#ffdad6'
  on-error-container: '#93000a'
  primary-fixed: '#71fe91'
  primary-fixed-dim: '#52e078'
  on-primary-fixed: '#002109'
  on-primary-fixed-variant: '#005321'
  secondary-fixed: '#dce2f7'
  secondary-fixed-dim: '#c0c6db'
  on-secondary-fixed: '#141b2b'
  on-secondary-fixed-variant: '#404758'
  tertiary-fixed: '#dce2f3'
  tertiary-fixed-dim: '#c0c7d6'
  on-tertiary-fixed: '#151c27'
  on-tertiary-fixed-variant: '#404754'
  background: '#f8f9fa'
  on-background: '#191c1d'
  surface-variant: '#e1e3e4'
typography:
  display-lg:
    fontFamily: Inter
    fontSize: 48px
    fontWeight: '700'
    lineHeight: 56px
    letterSpacing: -0.02em
  headline-lg:
    fontFamily: Inter
    fontSize: 32px
    fontWeight: '700'
    lineHeight: 40px
    letterSpacing: -0.01em
  headline-lg-mobile:
    fontFamily: Inter
    fontSize: 28px
    fontWeight: '700'
    lineHeight: 36px
  headline-md:
    fontFamily: Inter
    fontSize: 24px
    fontWeight: '600'
    lineHeight: 32px
  body-lg:
    fontFamily: Inter
    fontSize: 18px
    fontWeight: '400'
    lineHeight: 28px
  body-md:
    fontFamily: Inter
    fontSize: 16px
    fontWeight: '400'
    lineHeight: 24px
  label-md:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: '600'
    lineHeight: 20px
    letterSpacing: 0.05em
  caption:
    fontFamily: Inter
    fontSize: 12px
    fontWeight: '500'
    lineHeight: 16px
rounded:
  sm: 0.25rem
  DEFAULT: 0.5rem
  md: 0.75rem
  lg: 1rem
  xl: 1.5rem
  full: 9999px
spacing:
  unit: 8px
  container-max: 1280px
  gutter: 24px
  margin-desktop: 64px
  margin-mobile: 20px
---

## Brand & Style
The design system is engineered for a premium tourism marketplace, blending the high-end utility of modern Silicon Valley aesthetics with the vibrant, trustworthy energy of Southeast Asian travel-tech. The personality is "Effortless Discovery"—positioning the platform as a sophisticated local fixer that is both technologically advanced and deeply accessible.

The visual style follows a **Modern Minimalist** approach with subtle **Glassmorphism** accents. It prioritizes clarity, heavy whitespace, and high-quality imagery of Bali to evoke a sense of calm and reliability. The interface should feel invisible, allowing the destination and the ease of booking to take center stage.

## Colors
The palette is rooted in a "Bright & Breezy" philosophy. 
- **Primary Green (#00B14F):** Used sparingly but impactfully for primary actions, success states, and brand identifiers. It represents growth, safety, and local vitality.
- **Surface Strategy:** The UI utilizes a layered white-on-gray approach. The main page background is `#F9FAFB`, while interactive cards and containers are pure `#FFFFFF` to create a natural "lift" without heavy shadows.
- **Typography Contrast:** We use `#111827` for high-impact readability in headers and `#6B7280` to reduce visual noise for meta-data and descriptions.
- **Dividers:** Use `#E5E7EB` for ultra-thin (1px) hairlines to maintain structure without cluttering the view.

## Typography
We employ **Inter** for its neutral, systematic, and highly legible characteristics. The type hierarchy is designed to be "Action-Oriented."
- **Headlines:** Feature tight letter-spacing and bold weights to establish an authoritative, "Apple-like" editorial feel.
- **Body:** Generous line-height (1.5x) ensures readability during long browsing sessions.
- **Micro-copy:** Labels use a slightly increased letter-spacing and semi-bold weight to remain distinct even at small sizes.

## Layout & Spacing
The layout follows a **Fluid Grid** model with strict adherence to an 8px square-grid system.
- **Desktop:** A 12-column grid with 24px gutters. Sections should have significant vertical padding (80px to 120px) to provide the "premium" airy feel.
- **Mobile:** A 4-column grid. Full-width bleed is used for image carousels, while text content maintains a 20px side margin.
- **Alignment:** Consistent use of left-alignment for text to maintain a clean vertical rhythm. Centered layouts are reserved exclusively for marketing hero sections.

## Elevation & Depth
This design system avoids heavy shadows in favor of **Tonal Layers** and **Soft Ambient Occlusion**.
- **Level 0 (Base):** `#F9FAFB` - The foundation.
- **Level 1 (Cards):** Pure White `#FFFFFF` with a 1px border of `#E5E7EB`.
- **Level 2 (Interactive):** Same as Level 1, but with a "Soft Ambient" shadow: `0px 10px 15px -3px rgba(0, 0, 0, 0.05)`.
- **Level 3 (Modals/Overlays):** Significant backdrop blur (12px) on a semi-transparent white overlay to create a glassmorphism effect, focusing the user's attention.

## Shapes
Shapes are friendly yet structured. 
- **Standard Radius:** 12px (0.75rem) for cards and input fields.
- **Large Radius:** 16px (1rem) for larger containers and featured gallery images.
- **Pill Shapes:** Used for category chips and primary CTA buttons to signal high interactivity.

## Components
- **Buttons:** Primary CTAs are Pill-shaped with a vibrant green background and white text. Secondary buttons use a white background with a 1px `#E5E7EB` border and charcoal text.
- **Cards:** Travel cards feature a fixed-aspect-ratio image (4:3) on top, 12px corner radius, and no border-radius on the image's bottom corners to sit flush against the content area.
- **Input Fields:** Soft gray background or white with a subtle border. On focus, the border transitions to the primary green with a 2px outer glow.
- **Chips:** Small, pill-shaped tags used for "Trending," "Eco-friendly," or "Local Choice." Use a light green tint (`#E6F7ED`) with green text for active states.
- **Navigation:** The active state in the navigation bar is indicated by a 2px green underline positioned 8px below the text, rather than a bold font change, to maintain horizontal alignment.
- **Search Bar:** A prominent, floating component with a heavy 32px radius (pill) and a soft shadow, often containing a green "Search" icon.