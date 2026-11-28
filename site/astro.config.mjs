import { defineConfig } from 'astro/config';
// SITE_URL / BASE_PATH come from the GitHub Actions deploy step (Pages project site by default).
export default defineConfig({
  site: process.env.SITE_URL || 'https://jonk808.github.io',
  base: process.env.BASE_PATH || '/maui-surf',
  trailingSlash: 'always',
  build: { inlineStylesheets: 'always' },
  compressHTML: true,
});
