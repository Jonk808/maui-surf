import { site, scores } from '../../lib/data';
export function getStaticPaths() {
  return [{ params: { file: 'site' } }, { params: { file: 'scores' } }, ...site.spots.map((s) => ({ params: { file: s.slug } }))];
}
export function GET({ params }: { params: { file: string } }) {
  const body = params.file === 'site' ? site : params.file === 'scores' ? scores : site.spots.find((s) => s.slug === params.file);
  return new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } });
}
