import type { APIRoute } from 'astro';
import fs from 'fs';
import path from 'path';
import { isSafeName } from '@lib/slug';

const REF_ROOT = path.join(process.cwd(), 'instagram', 'references');

const IMG_EXT = new Set(['.png', '.jpg', '.jpeg', '.webp', '.gif', '.avif']);

export const GET: APIRoute = async ({ params }) => {
  try {
    const slug = params.slug;
    if (!isSafeName(slug)) return new Response('bad request', { status: 400 });

    const dir = path.join(REF_ROOT, slug);
    if (!fs.existsSync(dir)) {
      return new Response(JSON.stringify([]), {
        headers: { 'Content-Type': 'application/json' },
      });
    }

    const files = fs
      .readdirSync(dir)
      .filter((f) => isSafeName(f) && IMG_EXT.has(path.extname(f).toLowerCase()))
      .map((f) => ({ file: f, url: `/api/instagram/references/${slug}/${encodeURIComponent(f)}` }));

    return new Response(JSON.stringify(files), {
      headers: { 'Content-Type': 'application/json' },
    });
  } catch {
    return new Response(JSON.stringify([]), {
      status: 500,
      headers: { 'Content-Type': 'application/json' },
    });
  }
};
