# Setup guide source

`setup-guide.html` and `by-Nuria-Setup-Guide.pdf` (one folder up) are built from these files.

    python3 docs/guide/src/build.py docs/guide/setup-guide.html
    node docs/guide/src/pdf.js "$PWD/docs/guide/setup-guide.html" docs/guide/by-Nuria-Setup-Guide.pdf

`pdf.js` uses Playwright's Chromium and prints how much room is left on each page
(a negative number means that page overflows). Screenshots live in `docs/guide/img`.

The cover artwork is a separate picture: `node docs/guide/src/cover.js` renders `cover-art.html`
at 3x into `img/cover-art.jpg`. (The PDF printer makes 3D-tilted pictures blurry, so the tilt is
baked into that image instead.)
