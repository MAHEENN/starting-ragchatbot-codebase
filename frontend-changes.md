# Frontend changes: dark/light theme toggle

Adds a button in the top-right corner that switches the UI between the existing dark theme and a new light theme. The choice is saved in `localStorage`. On a first visit, the theme follows the OS setting (`prefers-color-scheme`).

## `frontend/index.html`
- A small inline script in `<head>` sets `data-theme="dark|light"` on `<html>` before the first paint (saved choice, else OS preference), so the page never flashes the wrong theme.
- New `<button id="themeToggle" class="theme-toggle">` at the top of `<body>` with two inline SVG icons (sun and moon). It is a native `<button>`, so Tab, Enter and Space all work. Its `aria-label`/`title` names the action ("Switch to light theme" or "Switch to dark theme").
- Bumped the cache-busting versions (`style.css?v=12`, `script.js?v=13`).

## `frontend/style.css`
- **Theme variables:** `:root` keeps the dark values and gains new variables for colours that were hard-coded before (`--code-bg`, `--link-color`, `--link-hover`, `--chip-hover-bg`, `--welcome-shadow`, `--send-hover-shadow`, `--error-text`, `--success-text`), plus `color-scheme: dark`.
- **Light theme:** `:root[data-theme="light"]` overrides every variable: background `#f8fafc`, surfaces `#ffffff`/`#f1f5f9`, text `#0f172a`/`#475569`, borders `#cbd5e1`, links `#1d4ed8`, darker error and success text, lighter shadows, and `color-scheme: light` (native scrollbars and inputs). Text/background pairs meet WCAG AA contrast. The primary blue stays the same, so white text on the send button and user bubbles is still readable.
- Replaced the hard-coded colours in source chips, inline code and `pre`, the welcome message shadow, the send button hover shadow, and error/success messages with the new variables so they adapt to both themes.
- Fixed the existing blockquote border, which used the undefined `var(--primary)`. It now uses `var(--primary-color)`.
- **Toggle button:** a 44px round button, `position: fixed` in the top-right, using the surface, border and shadow variables. Hover, active and `:focus-visible` states (focus ring) match the other controls. The sun and moon icons cross-fade with a rotate and scale animation. The dark theme shows the sun and the light theme shows the moon.
- **Smooth switch:** while the `html.theme-transition` class is present, background, text, border and shadow colours animate over 0.3s. The class is only added during a switch, so normal hover timings are unchanged.
- `prefers-reduced-motion` turns these animations off.
- **Mobile (≤768px):** the button is slightly smaller (40px), and the chat area has extra top padding so the button doesn't cover the first message.

## `frontend/script.js`
- New functions `getTheme()`, `setTheme(theme)`, `toggleTheme()` and `updateThemeToggle(theme)`.
- `setTheme` adds `theme-transition` for 350ms, sets `data-theme` on `<html>`, saves the choice to `localStorage` (errors ignored, e.g. private mode) and updates the button's label.
- A click listener is added in `setupEventListeners()`. The label is set on load in `DOMContentLoaded`.

## Verified (Playwright, Chromium)
- Dark and light themes render correctly: sidebar, course list, suggested questions, welcome message, user and assistant messages, markdown (inline code, code block, blockquote), source chips (linked and static), input and send button.
- Pressing Enter on the focused button switches the theme, shows the focus ring, updates the `aria-label` and saves the choice. The theme is still applied after a page reload.
- No new console errors.
