# Dashboard design

TubePilot should look like a video tool (think editor or creator studio), not a website:
a dark, focused workspace where the videos and thumbnails are the brightest things on screen.

```css
:root {
  --bg: #0d0f13;      --side: #111318;   --card: #161920;   --card-2: #1b1f27;  --tile: #1f242d;
  --border: #252a33;  --border-2: #323845;
  --text: #eceef2;    --text-2: #b4bbc7; --muted: #7c8493;
  --accent: #ff5a4e;  --accent-2: #ff7268; --accent-soft: rgba(255,90,78,.12);
  --gold: #f2b84b;    --ok: #3ccf8e;
  --radius: 8px;
}
```

- Layout: fixed left sidebar (logo, labelled navigation, review badge) and a sticky top bar
  with the channel switcher and a "New video" button. Content max 1240px.
- Phones (under 820px): the sidebar turns into a bottom tab bar with labels; the top bar shows the logo.
- Font: Inter, 14.5px base, headings 700, page titles 22-28px. Numbers use tabular figures.
- Cards: flat, 1px border, 8px radius, no shadows or hover lifts; hover only changes the border/fill.
- One accent (coral) for primary actions and the current tab; gold for warnings, green for "done".
- Motion: short (0.15-0.35s) and functional; respect reduced motion.
- Screens: Studio · Ideas · Videos (review) · Channels · Settings, plus the "Ask TubePilot" side panel.
