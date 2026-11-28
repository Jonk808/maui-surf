import { site } from '../lib/data';
// Rebuilt every hour; lastmod follows the forecast issue time so crawlers see fresh spot pages.
export function GET({ site: origin }: { site: URL }) {
  const base = import.meta.env.BASE_URL.replace(/\/$/, '');
  const abs = (p: string) => new URL(base + p, origin).toString();
  const urls = [
    { loc: abs('/'), lastmod: site.generated, freq: 'hourly', pri: '1.0' },
    ...site.spots.map((s) => ({ loc: abs(`/spots/${s.slug}/`), lastmod: s.issued || site.generated, freq: 'hourly', pri: '0.9' })),
    { loc: abs('/wind/'), lastmod: site.generated, freq: 'hourly', pri: '0.9' },
    { loc: abs('/featured/'), lastmod: site.generated, freq: 'daily', pri: '0.4' },
    { loc: abs('/track-record/'), lastmod: site.generated, freq: 'daily', pri: '0.6' },
    { loc: abs('/news/'), lastmod: site.generated, freq: 'hourly', pri: '0.6' },
    { loc: abs('/method/'), lastmod: '2026-11-28', freq: 'monthly', pri: '0.3' },
  ];
  const xml = `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n` +
    urls.map((u) => `  <url><loc>${u.loc}</loc><lastmod>${u.lastmod}</lastmod><changefreq>${u.freq}</changefreq><priority>${u.pri}</priority></url>`).join('\n') +
    `\n</urlset>\n`;
  return new Response(xml, { headers: { 'Content-Type': 'application/xml' } });
}
