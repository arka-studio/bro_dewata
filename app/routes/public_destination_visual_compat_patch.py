from __future__ import annotations

from app.routes import public_destination_performance_patch as performance_patch

# Keep the destination detail page pixel-compatible with its former inline
# Tailwind configuration. The shared production Tailwind config intentionally
# does not define these page-specific aliases and uses a slightly different
# default radius/blur scale.
_COMPATIBILITY_CSS = r"""
  .bg-surface-variant { background-color: #e1e3e4; }
  .border-surface-variant { border-color: #e1e3e4; }
  .hover\:bg-surface-variant:hover { background-color: #e1e3e4; }
  .text-\[\#F59E0B\] { color: #f59e0b; }
  .rounded { border-radius: .25rem; }
  .backdrop-blur-xl {
    --tw-backdrop-blur: blur(24px);
    -webkit-backdrop-filter: var(--tw-backdrop-blur) var(--tw-backdrop-brightness)
      var(--tw-backdrop-contrast) var(--tw-backdrop-grayscale)
      var(--tw-backdrop-hue-rotate) var(--tw-backdrop-invert)
      var(--tw-backdrop-opacity) var(--tw-backdrop-saturate)
      var(--tw-backdrop-sepia);
    backdrop-filter: var(--tw-backdrop-blur) var(--tw-backdrop-brightness)
      var(--tw-backdrop-contrast) var(--tw-backdrop-grayscale)
      var(--tw-backdrop-hue-rotate) var(--tw-backdrop-invert)
      var(--tw-backdrop-opacity) var(--tw-backdrop-saturate)
      var(--tw-backdrop-sepia);
  }
"""

if _COMPATIBILITY_CSS not in performance_patch._PAGE_THEME_STYLE:
    performance_patch._PAGE_THEME_STYLE = performance_patch._PAGE_THEME_STYLE.replace(
        "</style>",
        f"{_COMPATIBILITY_CSS}</style>",
        1,
    )
