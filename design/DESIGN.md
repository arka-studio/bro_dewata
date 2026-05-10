---
name: Island Minimalist
colors:
  surface: '#fcf8fa'
  surface-dim: '#dcd9db'
  surface-bright: '#fcf8fa'
  surface-container-lowest: '#ffffff'
  surface-container-low: '#f6f3f4'
  surface-container: '#f0edee'
  surface-container-high: '#eae7e9'
  surface-container-highest: '#e5e2e3'
  on-surface: '#1b1b1d'
  on-surface-variant: '#45464c'
  inverse-surface: '#303031'
  inverse-on-surface: '#f3f0f1'
  outline: '#76777d'
  outline-variant: '#c6c6cd'
  surface-tint: '#575e70'
  primary: '#000000'
  on-primary: '#ffffff'
  primary-container: '#141b2b'
  on-primary-container: '#7d8497'
  inverse-primary: '#c0c6db'
  secondary: '#585f6c'
  on-secondary: '#ffffff'
  secondary-container: '#dce2f3'
  on-secondary-container: '#5e6572'
  tertiary: '#000000'
  on-tertiary: '#ffffff'
  tertiary-container: '#261906'
  on-tertiary-container: '#968065'
  error: '#ba1a1a'
  on-error: '#ffffff'
  error-container: '#ffdad6'
  on-error-container: '#93000a'
  primary-fixed: '#dce2f7'
  primary-fixed-dim: '#c0c6db'
  on-primary-fixed: '#141b2b'
  on-primary-fixed-variant: '#404758'
  secondary-fixed: '#dce2f3'
  secondary-fixed-dim: '#c0c7d6'
  on-secondary-fixed: '#151c27'
  on-secondary-fixed-variant: '#404754'
  tertiary-fixed: '#f9debf'
  tertiary-fixed-dim: '#dcc2a4'
  on-tertiary-fixed: '#261906'
  on-tertiary-fixed-variant: '#55442d'
  background: '#fcf8fa'
  on-background: '#1b1b1d'
  surface-variant: '#e5e2e3'
typography:
  display:
    fontFamily: Inter
    fontSize: 48px
    fontWeight: '700'
    lineHeight: '1.1'
    letterSpacing: -0.02em
  headline-lg:
    fontFamily: Inter
    fontSize: 32px
    fontWeight: '700'
    lineHeight: '1.2'
    letterSpacing: -0.01em
  headline-lg-mobile:
    fontFamily: Inter
    fontSize: 28px
    fontWeight: '700'
    lineHeight: '1.2'
    letterSpacing: -0.01em
  headline-md:
    fontFamily: Inter
    fontSize: 24px
    fontWeight: '600'
    lineHeight: '1.3'
    letterSpacing: -0.01em
  body-lg:
    fontFamily: Inter
    fontSize: 18px
    fontWeight: '400'
    lineHeight: '1.6'
    letterSpacing: '0'
  body-md:
    fontFamily: Inter
    fontSize: 16px
    fontWeight: '400'
    lineHeight: '1.5'
    letterSpacing: '0'
  label-sm:
    fontFamily: Inter
    fontSize: 12px
    fontWeight: '600'
    lineHeight: '1'
    letterSpacing: 0.05em
  label-xs:
    fontFamily: Inter
    fontSize: 11px
    fontWeight: '500'
    lineHeight: '1'
    letterSpacing: '0'
rounded:
  sm: 0.25rem
  DEFAULT: 0.5rem
  md: 0.75rem
  lg: 1rem
  xl: 1.5rem
  full: 9999px
spacing:
  unit: 8px
  container-max: 1200px
  gutter: 24px
  margin-mobile: 20px
  margin-desktop: 40px
  stack-lg: 64px
  stack-md: 32px
  stack-sm: 16px
---

## Brand & Style

The design system is built upon the intersection of tropical luxury and high-precision minimalism. It evokes the serenity of a high-end Balinese resort through an "Apple-style" lens—prioritizing clarity, generous negative space, and intentionality in every pixel. 

The aesthetic is ultra-clean and sophisticated, avoiding visual clutter to allow high-quality travel photography to serve as the primary emotional driver. The style is strictly minimalist, utilizing a "white-on-white" layering technique where depth is communicated through subtle 1px strokes rather than heavy shadows. The result is a UI that feels airy, premium, and effortless.

## Colors

The palette for this design system is monochromatic and restrained to maintain a premium feel. 

*   **Primary Text (#111827):** Deep Slate is used for all primary headings and core UI text to ensure maximum readability and a grounded, authoritative presence.
*   **Secondary Text (#6B7280):** Cool Gray is reserved for metadata, labels, and supporting descriptions, providing a soft hierarchy that reduces visual noise.
*   **Background (#FFFFFF):** The primary canvas is pure white, creating an expansive, gallery-like environment.
*   **Borders (#E5E7EB):** A subtle hairline gray is used for containment when whitespace alone is insufficient for grouping.
*   **Surfaces (#F9FAFB):** An ultra-light tint used sparingly for subtle background offsets in complex layouts.

## Typography

This design system utilizes **Inter** for its modern, neutral, and highly legible characteristics. The typographic scale is designed to create a clear sense of order.

**Headlines** are bold and crisp, using tighter letter spacing to create a cohesive "block" look that commands attention. **Body text** is optimized for long-form travel guides with a generous line height (1.5x–1.6x) to ensure comfort. **Labels** are kept small and clean, often using uppercase with slight tracking to differentiate them from body copy without requiring additional color weight.

## Layout & Spacing

The layout philosophy follows a **fixed-grid** model for desktop and a **fluid-grid** model for mobile. High whitespace is the defining characteristic of the spatial rhythm.

1.  **Grid Model:** A 12-column grid is used for desktop (1200px max-width). For mobile, a single-column layout with 20px side margins is standard.
2.  **Rhythm:** An 8px base unit governs all spacing. Vertical stack spacing is intentionally large (64px+) between major sections to allow the content to "breathe," echoing the open landscapes of Bali.
3.  **Containment:** Elements are grouped using whitespace rather than boxes wherever possible. If containment is necessary, use the 1px subtle border defined in the color palette.

## Elevation & Depth

This design system rejects heavy drop shadows in favor of a flat, architectural depth model. Visual hierarchy is achieved through:

*   **Low-Contrast Outlines:** Use 1px hairline strokes (#E5E7EB) to define card boundaries or input areas.
*   **Z-Axis Layering:** Depth is signaled by stacking elements. For example, a "floating" navigation bar stays pinned to the top with a subtle background blur (backdrop-filter: blur(20px)) rather than a shadow.
*   **Tonal Variation:** Use the Accent Surface (#F9FAFB) to distinguish secondary content areas from the primary white background.
*   **Interaction States:** On hover, elements may transition from a 1px border to a slightly darker stroke or a very soft, nearly invisible ambient glow (0px 4px 20px rgba(0,0,0,0.04)).

## Shapes

The shape language combines geometric precision with soft, approachable edges.

*   **Primary Elements:** Buttons utilize a `rounded-full` (pill) shape to provide a friendly, high-end feel that contrasts with the structured grid.
*   **Inputs & Containers:** Form fields and card components utilize `rounded-2xl` (16px/1rem). This radius is large enough to feel modern and premium, echoing modern mobile OS aesthetics.
*   **Icons:** Use a 2px stroke weight with slightly rounded caps to match the typography's weight and the UI's corner radius.

## Components

### Buttons
*   **Primary:** Pill-shaped (`rounded-full`), Deep Slate (#111827) background, White text. Large touch targets (min-height: 56px).
*   **Secondary:** Pill-shaped, 1px border (#E5E7EB), Deep Slate text. 
*   **Tertiary:** Text-only with a subtle underline or arrow icon, using 600 weight.

### Input Fields
*   **Style:** `rounded-2xl` with a 1px border (#E5E7EB).
*   **Height:** 56px to ensure a "large touch target" feel.
*   **Typography:** Label-sm sits above the input; placeholder text uses Secondary Text color.

### Cards
*   **Structure:** No shadows. Use 1px borders or pure whitespace.
*   **Content:** Large image headers with 0px top-radius (if full bleed) or matching `rounded-2xl` if inset. 
*   **Padding:** Generous internal padding (24px or 32px).

### Selection Controls
*   **Checkboxes/Radios:** Clean geometric shapes with a 2px stroke. The active state uses the Primary Text color.
*   **Chips:** Pill-shaped, small (32px height), used for filtering locations (e.g., "Ubud," "Seminyak").

### Navigation
*   **Header:** Fixed position, pure white background with 90% opacity and backdrop blur. Minimalist icons and sophisticated sans-serif links.