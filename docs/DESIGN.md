# Dashboard design

by Nuria is a tool, and it should feel like a well-made one. It has warm near-black surfaces, hairline edges,
crisp type and one golden accent: the "light" in Nuria. Depth comes from layered surfaces and fine top-edge
highlights, never from glows, neon or gradient text. Motion is what makes it feel premium. Every change is
smooth and short, and it is never in the way.

## Themes

**Night** is the default. **Day** is warm paper with white cards. The moon/sun button in the top bar switches
between them: the new theme opens as a circle from the button (View Transitions). The choice is saved, and it
is applied in `index.html` before anything is drawn, so the page never flashes the other theme.

```css
/* Night */
--bg: #0b0a09;  --panel: #100f0d;  --card: #151412;  --card-2: #1a1916;  --tile: #1e1c19;  --field: #0d0c0b;
--border: rgba(255,244,228,.075);  --border-2: .12;  --border-3: .2;
--text: #f3efe8;  --text-2: #b5aea3;  --muted: #7c766c;
--light: #e3b55b;  /* the one accent: active nav icon, tab line, progress, checkboxes, the logo's dot */
--ok: #63c895;  --danger: #f2846c;  --gold: #e9c277;  --info: #7fadef;
/* Day */
--bg: #efede8;  --panel: #fbfaf8;  --card: #fff;  --text: #17150f;  --light: #b8852c;
```

## Type, shape, layout

- Font: **Geist** for everything, with **Geist Mono** for small labels, numbers in badges, keyboard keys and
  table heads. Both are OFL, served by Google Fonts. Titles are 600-620 weight with tight letter-spacing.
- Radius 12px for cards, 10px for buttons and fields, 16px for the main panel. Cards have a 1px edge and a
  faint top highlight.
- Layout: a sidebar holding the logo, a "New video" button (key N) and the navigation. The pages sit in an
  inset rounded panel. The top bar inside the panel has the channel switcher (a coloured initial), the page
  name, search (Ctrl K / Cmd K) and the theme button.
- Phones (under 820px): the navigation becomes a floating glass dock at the bottom. The top bar shows the
  logo, the channel, search and theme.

## Motion (all in `app.css` + the "feel" section of `app.js`)

- **The logo** draws its N, then the golden dot appears; on hover, a ring of light ripples from the dot.
- **Pages**: the old page blurs out. The new one rises out of a soft blur, block after block. A thin golden
  bar runs along the top while anything loads.
- **Sliding indicators**: one pill glides with a slight spring to the chosen item in the sidebar, the tabs
  (a golden line) and every segmented switch. Autopilot's pill turns gold for "Review first" and green for
  "Full auto".
- **Lit edges**: the edge of a card lights up where the pointer is.
- **Motes of light** drift up behind the Studio greeting and the login. They step aside for the pointer and
  pause when the tab is hidden.
- **The topic box** types out suggestions: your own unused ideas when there are some. Tab takes the
  suggestion shown.
- **Numbers count up**, the step tracker fills with a moving sheen, toasts spring in with an icon and a time
  line (hover pauses them), and checkboxes pop.
- **Search** (Ctrl K / Cmd K, or /): pages, actions, channels and recent videos, all driven by the keyboard.
- **Less text**: any field hint longer than a few words becomes an (i). It explains on hover, focus or tap.
- Everything respects "reduce motion": movement is switched off and quick fades are kept.

## Names

- **by Nuria** in the logo, titles and the home-screen app; **Nuria** in sentences ("Ask Nuria").
  The Python package, server folders and the `tubepilot` service keep their old names.
- Red is only for problems (failed, delete). Gold is for "waiting", warnings and the accent. Green means "done".
- Screens: Studio · Ideas · Videos (review) · Analytics · Channels · Settings, plus the "Ask Nuria" side panel.
