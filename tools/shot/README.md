# A browser for tests and pictures

Some tests press buttons in a real browser, and all pictures of the README are made with one.
Both use the Playwright of this folder. The program itself never needs it.

```sh
cd tools/shot
npm ci
npx playwright-core install chromium
```

On Linux, Chromium may ask for some system libraries. This installs them, with sudo: `npx playwright-core install-deps chromium`.
The pictures also need `ffmpeg` with WebP.
