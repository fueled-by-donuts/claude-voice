---
version: alpha
name: Claude Voice
description: A free app that reads Claude Code's replies out loud and shows which session is speaking, in the MacBook's notch or in a floating pill on any computer.
# The stylesheets and pages that hold the shipped values, as paths or globs. Before anything ships, write "code: none".
# The app (app/main.swift, app/setup.swift, pill/claude_voice_overlay.pyw) is not listed: the check can't read Swift or Python.
code:
  - docs/style.css
  - docs/index.html
# The names are the same in every project, the values are this project's own. Add names it needs.
# A product with one theme keeps one of light and dark. A color that differs per theme, such as primary, goes under both.
# A see-through color keeps its alpha, as "#RRGGBBAA".
colors:
  ink: "#111111"
  snow: "#F2F2F2"
  paper: "#FFFFFF"
  night: "#0E0E0E"
  blue: "#0A84FF"
  blue-deep: "#0062CC"
  primary-hover: "{colors.blue-deep}"
  island: "#000000"
  on-island: "{colors.paper}"
  on-island-muted: "#98989F"
  island-edge: "#333333"
  island-hover: "#FFFFFF29"
  pill: "#1C1C1E"
  pill-line: "#3A3A3C"
  pill-button: "#2C2C2E"
  on-pill: "#F2F2F7"
  on-pill-muted: "#8E8E93"
  stop: "#FF453A"
  badge-pink: "#CC5BD6"
  badge-sky: "#4F9FD6"
  badge-amber: "#D99A3A"
  badge-violet: "#BF5AF2"
  light:
    primary: "{colors.ink}"
    on-primary: "{colors.paper}"
    surface: "{colors.paper}"
    surface-raised: "{colors.paper}"
    surface-well: "#ECECEE"
    surface-hover: "{colors.light.surface-well}"
    surface-selected: "{colors.light.surface-well}"
    on-surface: "{colors.ink}"
    on-surface-muted: "#48484D"
    on-surface-link: "{colors.ink}"
    on-surface-error: "{colors.ink}"
    accent-text: "{colors.blue-deep}"
    line: "#DCDCDF"
    line-strong: "{colors.ink}"
    focus: "{colors.blue}"
  dark:
    primary: "{colors.snow}"
    on-primary: "{colors.night}"
    surface: "{colors.night}"
    surface-raised: "{colors.night}"
    surface-well: "{colors.pill}"
    surface-hover: "{colors.dark.surface-well}"
    surface-selected: "{colors.dark.surface-well}"
    on-surface: "{colors.snow}"
    on-surface-muted: "#DCDCE2"
    on-surface-link: "{colors.snow}"
    on-surface-error: "{colors.snow}"
    accent-text: "#A6D2FF"
    line: "#2A2A2D"
    line-strong: "{colors.snow}"
    focus: "{colors.blue}"
  disabled: "{colors.pill-button}"
  on-disabled: "{colors.on-pill-muted}"
typography:
  headline-lg:
    fontFamily: Archivo
    fontSize: 60px
    fontWeight: 800
    lineHeight: 1.05
    letterSpacing: -0.02em
  headline-md:
    fontFamily: Archivo
    fontSize: 40px
    fontWeight: 800
    lineHeight: 1.05
    letterSpacing: -0.02em
  body-md:
    fontFamily: Archivo
    fontSize: 17px
    fontWeight: 400
    lineHeight: 1.55
  body-sm:
    fontFamily: Archivo
    fontSize: 15px
    fontWeight: 400
    lineHeight: 1.55
  label-md:
    fontFamily: Archivo
    fontSize: 18px
    fontWeight: 800
    lineHeight: 1.55
  label-sm:
    fontFamily: Archivo
    fontSize: 15px
    fontWeight: 700
    lineHeight: 1.55
  code:
    fontFamily: ui-monospace
    fontSize: 14px
    fontWeight: 400
    lineHeight: 1.6
  island-title:
    fontFamily: Archivo
    fontSize: 13px
    fontWeight: 600
    lineHeight: 1.3
  island-sub:
    fontFamily: Archivo
    fontSize: 11.5px
    fontWeight: 400
    lineHeight: 1.3
  pill-title:
    fontFamily: Segoe UI
    fontSize: 13px
    fontWeight: 600
    lineHeight: 1.3
  pill-label:
    fontFamily: Segoe UI
    fontSize: 12px
    fontWeight: 400
    lineHeight: 1.55
  badge:
    fontFamily: ui-rounded
    fontSize: 20px
    fontWeight: 700
    lineHeight: 1.55
rounded:
  control: 10px
  card: 12px
  island: 24px
  pill: 22px
  pill-button: 13px
  badge: 10px
spacing:
  tap: 40px
  button: 52px
  button-sm: 44px
  stack: 14px
  gap: 32px
  section: 104px
  margin: 64px
  page: 820px
motion:
  state-change:
    duration: 0ms
    timingFunction: linear
  bars:
    duration: 900ms
    timingFunction: ease-in-out
  demo-loop:
    duration: 6000ms
    timingFunction: linear
# These use the light colors. In the dark theme, read {colors.light.x} as {colors.dark.x}.
components:
  button-primary:
    backgroundColor: "{colors.light.primary}"
    textColor: "{colors.light.on-primary}"
    typography: "{typography.label-md}"
    rounded: "{rounded.control}"
    height: "{spacing.button}"
    padding: 0 24px
  button-primary-hover:
    backgroundColor: "{colors.primary-hover}"
    textColor: "{colors.paper}"
  button-secondary:
    backgroundColor: "{colors.pill-button}"
    textColor: "{colors.paper}"
    typography: "{typography.label-sm}"
    rounded: "{rounded.control}"
    height: "{spacing.button-sm}"
    padding: 0 14px
  button-secondary-hover:
    backgroundColor: "{colors.pill-line}"
    textColor: "{colors.paper}"
  button-disabled:
    backgroundColor: "{colors.disabled}"
    textColor: "{colors.on-disabled}"
    typography: "{typography.label-sm}"
    rounded: "{rounded.control}"
    height: "{spacing.button-sm}"
    padding: 0 14px
  link:
    textColor: "{colors.light.on-surface-link}"
    typography: "{typography.body-md}"
  field:
    backgroundColor: "{colors.light.surface-raised}"
    textColor: "{colors.light.on-surface}"
    typography: "{typography.body-md}"
    rounded: "{rounded.control}"
    height: "{spacing.button}"
    padding: 0 24px
  row:
    backgroundColor: "{colors.light.surface-raised}"
    textColor: "{colors.light.on-surface}"
    typography: "{typography.body-md}"
    height: 62px
    padding: 18px 0
  card:
    backgroundColor: "{colors.light.surface-raised}"
    textColor: "{colors.light.on-surface}"
    rounded: "{rounded.card}"
    padding: 12px 14px
  island:
    backgroundColor: "{colors.island}"
    textColor: "{colors.on-island}"
    typography: "{typography.island-title}"
    rounded: "{rounded.island}"
    width: 440px
    padding: 34px 16px 14px
  island-muted:
    backgroundColor: "{colors.island}"
    textColor: "{colors.on-island-muted}"
    typography: "{typography.island-sub}"
  pill:
    backgroundColor: "{colors.pill}"
    textColor: "{colors.on-pill}"
    typography: "{typography.pill-title}"
    rounded: "{rounded.pill}"
    width: 490px
    height: 60px
    padding: 0 10px 0 12px
  pill-muted:
    backgroundColor: "{colors.pill}"
    textColor: "{colors.on-pill-muted}"
    typography: "{typography.pill-label}"
  pill-button:
    backgroundColor: "{colors.pill-button}"
    textColor: "{colors.on-pill}"
    typography: "{typography.pill-label}"
    rounded: "{rounded.pill-button}"
    height: 26px
    padding: 0 11px
  badge:
    backgroundColor: "{colors.badge-pink}"
    textColor: "{colors.paper}"
    typography: "{typography.badge}"
    rounded: "{rounded.badge}"
    width: 38px
    height: 38px
  bars:
    backgroundColor: "{colors.blue}"
    rounded: 9px
    width: 3px
    height: 22px
---

# Claude Voice

These rules decide what ships. A color or font that isn't in this file isn't in the product. A draft may break any rule if it says which one and why.

Each rule ends with how a break is caught: `[lint]` a command fails, `[axe]` an accessibility test fails, `[review]` someone looks at the screen.

## Overview

- **What it is:** a free app that reads each Claude Code reply out loud and shows which session is speaking, at the top of the screen. It runs on macOS, Windows and Linux.
- **Who it is for:** a developer who runs several Claude Code sessions, wants to hear the answers, and wants one click back to the session that spoke.
- **Looks like:** the top edge of a screen. A black island hangs from the top of the page where a MacBook's notch would be, and the page's own links sit on each side of it like a menu bar. See `@docs/island.jpg`.
- **Never looks like:** an app store page or a voice assistant. It has no microphone, no face, no waveform art and no chat bubble. It only reads and shows.

## Logo

- **Files:** not chosen yet. The stand-in is `@docs/favicon.svg`, a white mark and a blue mark on a black square, with `@docs/touch-icon.png` for phones.
- **Shows:** nothing settled yet; the stand-in is two sound-wave shapes.
- **No logo puts the blue on a dark background; its two colorings are white on `blue`, and yellow.** [review]
  Why: in the first set of new drawings, every one in blue on dark was turned down.
  <!-- 2026-12-26: the owner, on that set -->
- **Every app icon and favicon has its own background.** [review]
  Why: it sits on white tabs and on dark sidebars, and a bare mark disappears on one of them.
  <!-- 2026-12-26: house rule icon-tile -->

## Colors

- `primary`, `primary-hover`, `on-primary`: the download button. It is `ink` with `paper` words on the light page, `snow` with `night` words on the dark one, and `blue-deep` with `paper` words under the pointer.
- `ink`, `snow`: every word, every 2px rule and the dark box that holds a command, and the page in the other theme's words.
- `paper`, `night`: the light page and the dark page.
- `surface`, `surface-raised`: the page, and the boxes on it, which are the same color.
- `surface-well`, `surface-hover`, `surface-selected`: the plate behind a drawing of the app; the page has no hover or selected row, so both are the plate's color.
- `on-surface`, `on-surface-muted`, `on-surface-link`, `on-surface-error`: words; the second is for small supporting lines. Links and errors are the color of the other words; the only colored words are "Opened" in `accent-text` and Stop in the pill drawing in `stop`.
- `accent-text`, `blue-deep`: blue words and the download button under the pointer, in the shade that reads on the page.
- `line`, `line-strong`, `focus`: the 1px lines in a list, the 2px rule between sections, and the 2px ring around a focused control.
- `blue`: the voice bars, the focus ring, the line under the chosen tab, and the ring around the session that opened.
- `island`, `on-island`, `on-island-muted`, `island-edge`, `island-hover`: the island, its title, its supporting line, its 1px outline in the dark theme, and the shade under the pointer on its title.
- `pill`, `pill-line`, `pill-button`, `on-pill`, `on-pill-muted`, `stop`: the pill, its 1px edge, its buttons, their words, its supporting line, and the Stop button's words, which fail 4.5:1 on a button.
- `badge-pink`, `badge-sky`, `badge-amber`, `badge-violet`: the badge of a project, as the page draws it; the app derives a color from the project name, and a read-aloud has its own indigo.
- `disabled`, `on-disabled`: a pill button that can't act, as Stop when nothing plays.
- **Themes:** light and dark, following the system; there is no switch. The island and the pill are dark in both.
- **No small text is set in `blue`; use `accent-text`.** [review]
  Why: the app's blue is too light for small text on white.
  <!-- 2026-12-21: docs/style.css:12, "the app's blue is too light for small text on white" -->
- **Every text, except on a disabled control, reaches 4.5:1 against what is behind it, in every theme; text of 24px, or 19px bold, reaches 3:1.** [axe]
  Why: this is the WCAG AA line, and below it people with moderately low vision lose the words.
  <!-- 2026-12-17: house rule contrast -->

## Typography

- `headline-lg`, `headline-md`: the title of a plain page, sized `clamp(34px, 4.6vw, 60px)`, and the title of each section and card, `clamp(28px, 3vw, 40px)`. All Archivo at 118% width.
- `body-md`, `body-sm`: a sentence on the page; the small line under a button and the footer, in `on-surface-muted`; the line under the page title is 19px. The menu bar is 15px at weight 600.
- `label-md`, `label-sm`: the download button; the Pause button and the supporting words inside a drawing; Copy is 14px at weight 600. A tab is 17px at weight 700, 118% width.
- `code`: a command, and nothing else.
- `island-title`, `island-sub`: the project name and the line under it in the island, at 1x. The island is drawn at 1.75x above 1240px, 1.3x down to 601px, and 1x under that.
- `pill-title`, `pill-label`: the same two lines in the pill, and the words on its buttons.
- `badge`: the letter in a badge, at 20px in the island at 1x.
- **Headings and buttons are Archivo at `font-variation-settings: "wdth" 118`; body text is at normal width.** [review]
  Why (inferred): the wide letters carry the page's character, and wide body text would be slow to read.
  <!-- 2026-12-20: docs/style.css:14, --wide -->
- **`headline-lg` runs from 34px on a phone to 60px from 1300px, and `headline-md` from 28px to 40px.** [review]
  Why (inferred): the headings have to fill the width on a phone and stop growing on a big screen.
  <!-- 2026-12-20: docs/style.css:28, clamp(34px, 4.6vw, 60px) and clamp(28px, 3vw, 40px) -->
- **Every number that updates or sits in a column uses `font-variant-numeric: tabular-nums`.** [review]
  Why: digits of different widths make a number jump as it changes and break the column.
  <!-- 2026-12-17: house rule tabular-numbers -->
- **Monospace is only for code and prompts; labels, captions and values never use it.** [review]
  Why (inferred): monospace labels are what a model reaches for by default, so they make a page look generated.
  <!-- 2026-12-16: house rule no-monospace -->

## Layout

- `stack`, `gap`, `section`, `margin`, `page`: the space under a paragraph; between the two columns of a section, which is 6vw wide and 32px high; above and below a section, from 48px on a phone to 104px from 1480px, so two blocks are two of them apart; the title of a plain page sits under that space, or under the island's 48px to 88px margin (`clamp(48px, 7vw, 88px)`); the space at each side of the window, 5vw and never under 16px; and the widest block inside a section, the install steps at 820px. A section has no widest size: it runs edge to edge. Text stops at 62 characters. Text starts at the left margin; the hero island and the demo are centered.
- `tap`, `button`, `button-sm`: the smallest height and width of anything you tap; the height of the download button; and the height of Pause and Copy.
- **On a phone:** from 900px down the two-column blocks of the hero, the jump section and the two drawings (cards side by side) stack, and the pill's plate is at least 240px high. From 600px down the lists of facts stack too, the island is 1x and full width, the plate is at least 190px high and the pill is drawn at 78%.
- **Each section after the first starts with a 2px rule in `line-strong` that runs from the left edge of the window to the right.** [review]
  Why (inferred): the rule is how the page is cut into parts without boxes.
  <!-- 2026-12-20: docs/style.css:34, .band -->
- **The two drawings of the app sit side by side, edge to edge, split by a 2px vertical rule and with no gap or border.** [review]
  Why (inferred): the island and the pill are two answers to one question and read best as a pair.
  <!-- 2026-12-20: docs/style.css:120, .designs -->
- **From 1001px up, the island hangs from the top edge of the page with square top corners, and nothing sits above it.** [review]
  Why (inferred): a notch is part of the screen's top edge, and a gap above would turn it into a floating box.
  <!-- 2026-12-20: docs/style.css:50, .island and .bar -->
- **Every tap target, except a link inside a sentence, is at least `{spacing.tap}` tall and wide.** [review]
  Why: a thumb misses a smaller one, or hits what is next to it.
  <!-- 2026-12-17: house rule tap-size -->
- **Every input sets its text at 16px or larger.** [review]
  Why: iOS Safari zooms the whole page when a smaller one gets focus.
  <!-- 2026-12-17: house rule input-text -->
- **No page scrolls sideways from 320px up; every word too long for its line wraps or ends in "…".** [review]
  Why: on a page wider than the phone, the end of every line is off the screen.
  <!-- 2026-07-03: house rule no-sideways-scroll -->
- **No font, picture or number moves anything else when it arrives.** [review]
  Why: the line someone reads, or the button they reach for, is no longer where it was.
  <!-- 2026-12-23: house rule nothing-jumps -->

## Elevation

- **Nothing has a blurred shadow; a box is marked by a 1px `line` border, and a plate by its own fill.** [review]
  Why (inferred): the page is flat like a screen, and a shadow would make the island look like a card.
  <!-- 2026-12-20: docs/style.css:111, .sessions li and .jump-demo -->
- **In the dark theme the island and the code box get a 1px outline in `island-edge`; in the light theme they have none.** [review]
  Why: black on a near-black page vanishes without an edge.
  <!-- 2026-12-20: docs/style.css:58 and 164 -->
- **The session that opened is marked by a 2px ring of `blue` outside its 1px border, which turns transparent.** [review]
  Why (inferred): the ring shows the click's result without adding a color or a shadow.
  <!-- 2026-12-20: docs/style.css:116, @keyframes hit -->

## Shapes

- `control`, `card`: the download button, Pause and the code box; a session in a list.
- `island`, `pill`, `pill-button`, `badge`: the island's bottom corners; the open pill, while the closed pill is a full capsule 36px high; a pill button, which is a capsule 26px high; and the badge, a square with corners at 27% of its side (10px at 38px), or a circle in the pill.
- **A selected, hovered or flagged row is tinted whole, never marked by a colored border on one side.** [review]
  Why: the side stripe is a mark of generated pages.
  <!-- 2026-12-16: house rule no-side-stripe -->

## Motion

- `state-change`: a color changing under the pointer. It is instant; only the demo's cursor and "Opened" fade.
- `bars`, `demo-loop`: the voice bars; and the 6s loop of the click demo, where a cursor moves to the name, the name gets an `island-hover` tint, and the session answers "Opened".
- **The voice bars are five bars 3px wide, 3px apart, from 4px to 22px high, with the middle three moving most, in the ratios 0.55, 0.8, 1, 0.8 and 0.55.** [review]
  Why: these are the numbers the app draws, so the page's drawing moves the way the real one does.
  <!-- 2026-12-20: docs/style.css:75, "as in the app"; app/main.swift:334 and :379, Dec 17 -->
- **Every movement stops under `prefers-reduced-motion: reduce`.** [review]
  Why: movement makes some people dizzy, and this setting is how they say so.
  <!-- 2026-12-17: house rule reduced-motion -->

## Pictures

- **Pictures:** drawings of the island and the pill made in HTML, and one screen recording of the island in `@docs/island.mp4`, with `@docs/demo.avif` in the README. A drawing shows only what the app has.
- **Icons:** the app's own symbols, in a 28px box with a 16px symbol at 1x in the island and a 16px symbol in the pill, in the color of the words next to them; the clock is an outline. The mute icon is a speaker with one diagonal stroke.
- **Charts:** none.
- **Every drawing of the app shows only the controls, words and colors the app has, in the app's order.** [review]
  Why: a drawing with an icon the app doesn't have was taken for a mock-up.
  <!-- 2026-12-22: the owner, on that drawing -->
- **Every island drawing wider than 600px has the voice menu, history, Stop or Replay, volume and mute, in that order.** [review]
  Why: this is the order the app shows them in, and a drawing in another order is a different app.
  <!-- 2026-12-20: docs/index.html:50; app/main.swift:547-582 -->
- **Every open pill has Stop and Replay as words, then history, volume and mute as icons.** [review]
  Why: the Windows and Linux pill draws them this way, and a drawing in another order is a different app.
  <!-- 2026-12-18: docs/index.html:112; pill/claude_voice_overlay.pyw:751-760 -->

## Voice & Content Strategy

- **Writes like this:** "With several sessions running, you see which one is talking. Click its name and you’re there."
- **Never like this:** "Our powerful AI voice assistant brings all of your coding sessions to life."
- **Capitals:** sentence case for headings, buttons and labels; "macOS", "Windows" and "Linux" keep their own.
- **The display on a Mac's notch is the island and the one on any other screen is the pill; whatever spoke is a session.** [review]
  Why (inferred): the page, the app and the README use these three words, and a fourth would read as a fourth thing.
  <!-- 2026-12-20: docs/index.html; README.md -->
- **Every error says what failed and what to do next, and every empty view says how to fill it.** [review]
  Why: "Something went wrong" leaves the reader with nothing to do. "Couldn't sign out. Try again." is enough.
  <!-- 2026-12-17: house rule error-text -->
- **One thing has one name on every screen.** [review]
  Why (inferred): people read two names as two things.
  <!-- 2026-12-17: house rule one-name -->
- **Every page says each thing once.** [review]
  Why (inferred): the second time reads as filler, and it goes stale when only the first is changed.
  <!-- 2026-12-23: house rule said-once -->
- **No line answers a question the reader didn't ask: how the page or a picture was made, a worry they didn't have, a welcome.** [review]
  Why: people skip a wall of text, and the line they came for goes with it.
  <!-- 2026-12-21: house rule nobody-asked -->
- **Every number and claim is one the product can prove.** [review]
  Why: an invented figure is a promise somebody has to keep.
  <!-- 2026-12-17: house rule no-unproven-claim -->

## Components

- `button-primary`, `button-secondary`, `button-disabled`: the download button is `.dl` in `@docs/style.css#download` with a 14px arrow before its words; Pause and Copy are `.play` and `.copy` in the same file, in black and in `pill-button`, 44px high; Copy has 8px corners, and Pause 16px at the sides. Two buttons in a row are 6px apart, as in the pill. Only the pill has a disabled one, and it has no outline.
- `link`: as `@docs/index.html#also`: its words are underlined, 3px under them, in the color of the text around it; a link on its own, as in the menu bar, has the color of the page's words and is underlined only under the pointer.
- `field`: not built yet. It is as high as the download button, with `control` corners and a 1px `line` border; its label goes `stack` above it in `label-sm` and `on-surface`, and its error goes 8px below it in `body-sm` and `on-surface-error`, as in the gap of `.sessions`.
- `row`: a line of a definition list, as `.facts` in `@docs/index.html`. Two rows are split by a 1px `line`, the last row has its line too, and the 18px above and below decide the height, not `row`'s 62px.
- `card`: a session in the list, as `.sessions` in `@docs/index.html#jump`. It has a 1px `line` border, `card` corners, 12px above and below and 14px at the sides; its name is 15px bold in `on-surface`, 12px after the badge. A card with a text and a small line, as in the figure captions: title `headline-md`, 20px, text `body-md`, `stack`, small line `body-sm` in `on-surface-muted`.
- `island`, `island-muted`: `.island` in `@docs/index.html#jump`, with badge, titles, bars and five icons side by side, the four groups 10px apart at 1x; from 600px down the first icon is gone and they are 6px apart.
- `pill`, `pill-muted`, `pill-button`: `.pill.open` and `.pill.closed` in `@docs/index.html#designs`. Open is 490px by 60px in the app and drawn 440px by 60px on the page; closed is 112px by 36px and has a badge and the bars only.
- `badge`, `bars`: `.badge` and `.bars` in `@docs/index.html#jump`. A badge is 38px at 1x, 20px letter in white, on one of the four badge colors on the page, with a circle in the pill.
- **States:** the download button turns `blue-deep` under the pointer; Copy turns `pill-line`; a tab is `on-surface-muted` until chosen, then `on-surface` over a 4px `blue` line. Focus is a 2px `blue` ring, 3px away on links and the download button, 2px away on tabs and Copy, and white on Pause. A closed muted pill shows "Muted" in `stop`, and its mute button is `stop` with a white icon.
- **Volume and mute are two buttons, in every drawing and every screen.** [review]
  Why (inferred): one press mutes, and nobody has to open the volume to find it.
  <!-- 2026-12-25: the owner, on the single control there was before -->
- **Every view has one `button-primary`; all its other buttons are `button-secondary`.** [review]
  Why (inferred): with several equal buttons people stop to compare instead of acting.
  <!-- 2026-12-17: house rule one-main-action -->
- **Every control has its own look for `:hover`, `:focus-visible`, `:active` and `:disabled`.** [review]
  Why (inferred): a control that doesn't react reads as broken, and a disabled one that looks idle gets clicked.
  <!-- 2026-12-22: house rule control-states -->
- **Every action works with the keyboard alone.** [review]
  Why: some people can't use a pointer, and a click handler on a `div` leaves them out.
  <!-- 2026-07-03: house rule keyboard -->
- **Every view that loads or runs something is drawn empty, running, partly done, failed and done.** [review]
  Why: people get stuck in the first four, and those are the ones nobody draws.
  <!-- 2026-12-17: house rule data-states -->
- **Every wait shows the step, the time or the count, never a spinner alone.** [review]
  Why: a spinner with no number tells people nothing.
  <!-- 2026-12-17: house rule waiting-progress -->
- **Every navigation, card and button link that leaves the site ends in a ↗ at 0.8em and 70% opacity, 0.25em after the words.** [review]
  Why (inferred): people know before they click that they are leaving.
  <!-- 2026-12-17: house rule leaving-arrow -->

## Do's and Don'ts

- **No gradient, glass, blurred shadow, emoji, filler stat, purple-to-blue palette, row of three icon cards or card inside a card, unless a name or a rule here asks for it.** [review]
  Why: these are what a model draws when nobody decided, so the page could belong to any product.
  <!-- 2026-12-17: house rule no-default-look -->
- **Every screen and mock uses real names, numbers and errors at their real length.** [review]
  Why: placeholder text hides the long names and large numbers that break a layout.
  <!-- 2026-12-17: house rule real-content -->
- **Every new screen, logo and icon is shown as a picture, in every theme and at phone width, before it ships.** [review]
  Why: the owner approves what they can see, and won't read a description of it.
  <!-- 2026-12-26: house rule shown-first -->

## Open questions

- Which logo it will be. Two colorings were kept, white on blue and yellow, and the drawing is not picked.
  Default: leave `@docs/favicon.svg` as it is and draw nothing new.
- The page has no disabled control and no field, so `button-disabled` uses the pill's dimmed Stop and `field` is a first guess.
  Default: build them as written here.
- Nothing on the page changes over time except the bars and the demo, so `state-change` is 0ms.
  Default: change colors instantly in anything new.
- The buttons in the app are 28px circles in the island, 30px circles and 26px capsules in the pill, under the 40px rule, and the page's drawings show them at that size.
  Default: draw the app at its real size, and make every new control on the site at least 40px.
- The Mac app's own pill is a frosted capsule with icon buttons, and its Swirl animation is blurred colored blobs; the page draws neither.
  Default: draw the pill as the Windows and Linux one, and leave Swirl out of the site.
- The Stop button's words, `stop` on `pill-button`, are 4.09:1, under 4.5:1.
  Default: words in new buttons use `on-pill`; `stop` marks only the muted state and the drawing of Stop.
- The letters on `badge-sky` and `badge-amber` are 2.9:1 and 2.4:1 on white, and every badge letter in the closed pill is 12.6px, under 4.5:1.
  Default: new badges use `badge-pink` or `badge-violet`, with a letter of 19px bold or more.
- Two gaps between columns: 32px in the first section and 48px in the one on jumping to a session.
  Default: 32px in anything new.
