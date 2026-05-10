/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "app/templates/**/*.html",
    "static/js/**/*.js",
  ],

  // Toggle via JS: document.documentElement.classList.toggle('dark')
  darkMode: "class",

  theme: {
    extend: {
      // ── Design-token colors via CSS custom properties ─────────────────────
      // All colors use the "R G B" channel format so Tailwind opacity
      // modifiers (e.g. bg-outline-variant/30) work correctly.
      colors: {
        // Surfaces
        "background":               "rgb(var(--ds-background) / <alpha-value>)",
        "surface":                  "rgb(var(--ds-surface) / <alpha-value>)",
        "surface-dim":              "rgb(var(--ds-surface-dim) / <alpha-value>)",
        "surface-container-lowest": "rgb(var(--ds-surface-container-lowest) / <alpha-value>)",
        "surface-container-low":    "rgb(var(--ds-surface-container-low) / <alpha-value>)",
        "surface-container":        "rgb(var(--ds-surface-container) / <alpha-value>)",
        "surface-container-high":   "rgb(var(--ds-surface-container-high) / <alpha-value>)",
        "surface-container-highest":"rgb(var(--ds-surface-container-highest) / <alpha-value>)",
        // Text
        "on-surface":               "rgb(var(--ds-on-surface) / <alpha-value>)",
        "on-surface-variant":       "rgb(var(--ds-on-surface-variant) / <alpha-value>)",
        "inverse-surface":          "rgb(var(--ds-inverse-surface) / <alpha-value>)",
        "inverse-on-surface":       "rgb(var(--ds-inverse-on-surface) / <alpha-value>)",
        // Primary
        "primary":                  "rgb(var(--ds-primary) / <alpha-value>)",
        "on-primary":               "rgb(var(--ds-on-primary) / <alpha-value>)",
        "primary-container":        "rgb(var(--ds-primary-container) / <alpha-value>)",
        "on-primary-container":     "rgb(var(--ds-on-primary-container) / <alpha-value>)",
        "inverse-primary":          "rgb(var(--ds-inverse-primary) / <alpha-value>)",
        // Secondary
        "secondary":                "rgb(var(--ds-secondary) / <alpha-value>)",
        "on-secondary":             "rgb(var(--ds-on-secondary) / <alpha-value>)",
        "secondary-container":      "rgb(var(--ds-secondary-container) / <alpha-value>)",
        "on-secondary-container":   "rgb(var(--ds-on-secondary-container) / <alpha-value>)",
        // Borders
        "outline":                  "rgb(var(--ds-outline) / <alpha-value>)",
        "outline-variant":          "rgb(var(--ds-outline-variant) / <alpha-value>)",
        // Error
        "error":                    "rgb(var(--ds-error) / <alpha-value>)",
        "on-error":                 "rgb(var(--ds-on-error) / <alpha-value>)",
        "error-container":          "rgb(var(--ds-error-container) / <alpha-value>)",
        "on-error-container":       "rgb(var(--ds-on-error-container) / <alpha-value>)",
      },

      // ── Typography scale ──────────────────────────────────────────────────
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui"],
        display:           ["Inter", "ui-sans-serif"],
        "headline-lg":     ["Inter", "ui-sans-serif"],
        "headline-md":     ["Inter", "ui-sans-serif"],
        "body-lg":         ["Inter", "ui-sans-serif"],
        "body-md":         ["Inter", "ui-sans-serif"],
        "label-sm":        ["Inter", "ui-sans-serif"],
        "label-xs":        ["Inter", "ui-sans-serif"],
      },

      fontSize: {
        "display":            ["48px", { lineHeight: "1.1", letterSpacing: "-0.02em", fontWeight: "700" }],
        "headline-lg":        ["32px", { lineHeight: "1.2", letterSpacing: "-0.01em", fontWeight: "700" }],
        "headline-lg-mobile": ["28px", { lineHeight: "1.2", letterSpacing: "-0.01em", fontWeight: "700" }],
        "headline-md":        ["24px", { lineHeight: "1.3", letterSpacing: "-0.01em", fontWeight: "600" }],
        "body-lg":            ["18px", { lineHeight: "1.6", letterSpacing: "0", fontWeight: "400" }],
        "body-md":            ["16px", { lineHeight: "1.5", letterSpacing: "0", fontWeight: "400" }],
        "label-sm":           ["12px", { lineHeight: "1",   letterSpacing: "0.05em", fontWeight: "600" }],
        "label-xs":           ["11px", { lineHeight: "1",   letterSpacing: "0", fontWeight: "500" }],
      },

      // ── Border radius ─────────────────────────────────────────────────────
      borderRadius: {
        "sm":      "0.25rem",   //  4px
        "DEFAULT": "0.5rem",    //  8px
        "md":      "0.75rem",   // 12px
        "lg":      "1rem",      // 16px
        "xl":      "1.5rem",    // 24px
        "2xl":     "1rem",      // maps rounded-2xl to 16px per DESIGN.md
        "full":    "9999px",
      },

      // ── Spacing tokens ────────────────────────────────────────────────────
      spacing: {
        "unit":           "8px",
        "gutter":         "24px",
        "margin-mobile":  "20px",
        "margin-desktop": "40px",
        "stack-sm":       "16px",
        "stack-md":       "32px",
        "stack-lg":       "64px",
        "container-max":  "1200px",
      },

      maxWidth: {
        "container": "1200px",
      },

      // ── Backdrop blur ─────────────────────────────────────────────────────
      backdropBlur: {
        "xl": "20px",
      },
    },
  },

  plugins: [],
};
