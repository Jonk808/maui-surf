import site from '../data/site.json';
import scores from '../data/scores.json';
import news from '../data/news.json';

export type Spot = (typeof site.spots)[number];
export { site, scores, news };

// optional: present after a backtest run
const bt = import.meta.glob('../data/backtest.json', { eager: true, import: 'default' });
export const backtest: any = Object.values(bt)[0] ?? null;

const DIRS = ['N','NNE','NE','ENE','E','ESE','SE','SSE','S','SSW','SW','WSW','W','WNW','NW','NNW'];
export const compass = (d: number) => DIRS[Math.floor((((d % 360) + 360) % 360 + 11.25) / 22.5) % 16];

export const u = (p: string) => (import.meta.env.BASE_URL.replace(/\/$/, '') + '/' + p.replace(/^\//, '')).replace(/\/+$/, '/') ;

export const range = (r?: number[] | null) => {
  if (!r) return '–';
  const [a, b] = r.map((x) => Math.round(x));
  if (b <= 0) return 'Flat';
  return a === b ? `${a}` : `${a}–${b}`;
};

const HST = 'Pacific/Honolulu';
export const hst = (iso: string, opts: Intl.DateTimeFormatOptions) =>
  new Intl.DateTimeFormat('en-US', { timeZone: HST, ...opts }).format(new Date(iso));
export const hstTime = (iso: string) => hst(iso, { weekday: 'short', hour: 'numeric' });
export const hstFull = (iso: string) => hst(iso, { weekday: 'short', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });

export const isOff = (r?: number[] | null) => !!r && r[1] <= 0;
export const levelClass = (l?: string) => (l ? 'conf-' + l.toLowerCase() : '');

export function spotBySlug(slug: string) {
  return site.spots.find((s) => s.slug === slug)!;
}

export const isDemo = (site as any).demo === true;
