# Third-party material in this folder

TubePilot's animated looks use these open resources. All of them allow commercial use and selling.

| File | What | Source | Licence |
|---|---|---|---|
| `icons.json.gz` | 5,683 line and solid icons (paths, names, tags) | Tabler Icons, https://tabler.io/icons, by Paweł Kuna and contributors | MIT |
| `pen-font.json.gz` | pen centre-lines and outlines of the Caveat typeface (Latin letters, digits, punctuation), plus centre-lines for a few symbols added by TubePilot | Caveat by Impallari Type (https://github.com/googlefonts/caveat); the letter centre-lines are taken from HyperFrames' hand-writing block (https://github.com/heygen-com/hyperframes) | Caveat: SIL Open Font License 1.1; HyperFrames: Apache 2.0 |
| `marker.svg` | the whiteboard marker | drawn for TubePilot | part of TubePilot |
| `eraser.svg` | the whiteboard eraser | drawn for TubePilot | part of TubePilot |
| `people.json.gz` | 16 doodle characters (drawing and the pen strokes that draw it) | Open Peeps by Pablo Stanley, https://www.openpeeps.com; the path data comes from react-peeps by Emre Çakır, https://github.com/CeamKrier/react-peeps (the pen strokes were traced by TubePilot) | drawings: CC0 (public domain); react-peeps: MIT |
| `countries.json.gz` | outlines of 241 countries and territories, with their common names | Natural Earth 1:50m admin-0 countries, https://www.naturalearthdata.com (borders as drawn de facto) | public domain |
| `geo.json.gz` | quiz facts: each country's continent, population, area and capital city, and big cities used as wrong answers | Natural Earth 1:50m admin-0 countries and populated places, https://www.naturalearthdata.com (a few capitals corrected by TubePilot, see `tools/build_doodles.py`) | public domain |

The custom icons in `tubepilot/animate/icons.py` (gold bars, scroll, debt chain, price up) were drawn for
TubePilot. The rendering engine is HyperFrames (Apache 2.0), installed with npm in `motion/`. The fonts used
by the premium look (Poppins, Anton) are in `tubepilot/assets/fonts` with their OFL licence files.

MIT licence (Tabler Icons):

Copyright (c) 2020-2026 Paweł Kuna

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without
limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the
Software, and to permit persons to whom the Software is furnished to do so, subject to the following
conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions
of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED
TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF
CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
DEALINGS IN THE SOFTWARE.

MIT licence (react-peeps):

Copyright (c) 2020-present, Emre Çakır.

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without
limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the
Software, and to permit persons to whom the Software is furnished to do so, subject to the following
conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions
of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED
TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF
CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
DEALINGS IN THE SOFTWARE.
