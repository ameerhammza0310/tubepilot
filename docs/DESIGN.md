# Dashboard design

by Nuria should feel calm and minimal: warm paper, near-black ink, thin lines and one quiet amber
accent. No glow, no gradients, no neon. The videos and thumbnails carry the colour; the tool stays quiet.

```css
:root {
  --bg: #f7f6f3;      --card: #ffffff;     --card-2: #fbfaf8;   --tile: #f1efea;
  --border: #e8e5df;  --border-2: #dcd8d0; --border-3: #c9c4ba;
  --text: #1d1c1a;    --text-2: #4d4a45;   --muted: #8b867e;
  --light: #c98a2b;   /* the one accent: brand dot, current tab marker, loading line */
  --danger: #b4452f;  --gold: #8f600f;     --ok: #2e7a55;       --info: #3b6ea8;
  --radius: 10px;
}
```

- Name: **by Nuria** in the logo, titles and the home-screen app; **Nuria** in sentences ("Ask Nuria").
  The Python package, server folders and the `tubepilot` service keep their old names.
- Logo: an ink rounded square with an off-white "N" and a small amber dot, like a full stop.
- Layout: fixed left sidebar (logo, labelled navigation, review badge) and a sticky, translucent top bar
  with the channel switcher and a "New video" button. Content max 1200px.
- Phones (under 820px): the sidebar turns into a bottom tab bar with labels; the top bar shows the logo.
- Type: Inter for everything you read and press (14.5px base, 550-600 for labels); Instrument Serif
  (OFL) for page titles, the wordmark and big numbers. Numbers use tabular figures.
- Cards: white on paper, 1px border, 10px radius, a barely-there shadow; on hover a soft shadow and a 1px lift.
- Buttons: primary is ink with light text; secondary is white with a thin border. Red is only for
  problems (failed, delete); amber/gold for "waiting" and warnings; green for "done".
- Motion: smooth and quiet (0.2-0.6s, ease-out): content fades up block after block, pages cross-fade,
  panels slide. Respect reduced motion.
- Screens: Studio · Ideas · Videos (review) · Analytics · Channels · Settings, plus the "Ask Nuria" side panel.
