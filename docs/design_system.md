# Interface design

The interface stays quiet so that documents, quotations and sources stand out. `frontend/src/app/globals.css` holds every token and
shared class; use those before adding a new style.

## Principles

- One accent color, for the main action, links and the selected source. Status text uses the warning and error colors, always with words.
- Space and tone separate areas. Lines appear only where rows or columns would otherwise run together. There are no cards, badges,
  gradients or decorative shadows; only floating menus and dialogs cast a shadow.
- Actions have text labels. An icon stands alone only for search, dictation, the sidebar and row menus, and always has an accessible name.
- The offline demo, simulated billing, limits, errors and missing permissions are stated in plain words where they matter.

## Messages

- An error says what happened and what to do, in one or two short sentences. `ErrorText` moves request IDs under **Technical details**.
- Every demo answer starts with the same notice, `DEMO_NOTICE`, with or without passages.
- The print view uses the light colors and the same rules: no boxes, one accent for sources, each passage once.

## Tokens

- **Theme.** Light is the default. Dark is a choice under Settings, Preferences, kept in this browser. `data-theme` on `<html>` selects the
  values, and a small script sets it before the first paint.
- **Type.** The system sans-serif everywhere, quotations included. 16px for reading, 14px for controls and 13px for details. Monospace is
  only for JSON and code.
- **Spacing.** Multiples of 4px. Controls are 32px high with a mouse, and 44px on touch screens and below 1024px.

## Layout

| Width | Documents | Conversation | Source |
| --- | --- | --- | --- |
| 1280px and up | Sidebar, 296px | Center, text up to 640px wide | Column on the right, 400px, when a source is chosen |
| 1024 to 1279px | Sidebar, replaced by an open source | Center | Column on the right |
| Below 1024px | Its own screen | Main screen | Its own screen |

- The question field sits below the conversation, never over it, and scrolls inside itself when a question is long.
- Shortened file names always keep their last words, because versions and annexes differ there. The full name is the control's accessible
  name and tooltip, and is written out in the row menu, the source and the phone document list.

## Accessibility

- Every dialog uses `ModalFrame`: it has a name, keeps keyboard focus inside, closes with Escape and returns focus to where it was opened.
- Menus follow the arrow keys, Home, End and Escape.
- `prefers-reduced-motion` and forced colors are respected.
- Browser tests cover these behaviors in Chromium. Safari, Firefox and screen readers have not been tested.
