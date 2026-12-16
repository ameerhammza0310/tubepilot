# Dashboard design (matches the owner's portfolio)

Minimal and calm: warm cream background, maroon accent, gold secondary, Inter font, soft cards.

```css
:root {
  --bg: #f5efe7;        --card: #ede5da;     --card-2: #e7ddd0;   --tile: #e6dccf;
  --border: #dacdbd;    --border-2: #cbbba8;
  --text: #22171a;      --text-2: #55474a;   --muted: #8a7b75;
  --accent: #6d1f2c;    --accent-2: #87293a; --accent-soft: rgba(109,31,44,.08);
  --gold: #a5814b;      --gold-soft: rgba(165,129,75,.14);
  --shadow: 0 1px 2px rgba(60,30,20,.04), 0 8px 24px -12px rgba(60,30,20,.12);
  --radius: 6px;        --ease: cubic-bezier(.22,1,.36,1);
}
```

- Font: Inter, 15px base, headings weight 800 with tight letter-spacing (-0.025em).
- Cards: `--card` fill, 1px `--border`, 6px radius, soft shadow.
- Buttons: 46px tall, maroon primary with shine sweep on hover, outline secondary; lift 2px on hover.
- Chips: pill, `--accent-soft` / `--gold-soft` backgrounds; small uppercase kickers.
- Background: two faint radial glows (gold top-right, maroon left) over `--bg`.
- Motion: soft, 0.35–0.8s with `--ease`; respect reduced-motion.
- Screens: Overview · Ideas · Review · Channels · Settings. Mobile friendly.
