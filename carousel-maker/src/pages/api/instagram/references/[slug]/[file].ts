import type { APIRoute } from 'astro';
import fs from 'fs';
import path from 'path';
import { isSafeName } from '@lib/slug';

const REF_ROOT = path.join(process.cwd(), 'instagram', 'references');

const MIME: Record<string, string> = {
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.gif': 'image/gif',
  '.avif': 'image/avif',
};

export const GET: APIRoute = async ({ params }) => {
  try {
    const slug = params.slug;
    if (!isSafeName(slug)) return new Response('{"error":"bad name"}', { status: 400, headers: { 'Content-Type': 'application/json' } });
    const file = params.file;
    if (!isSafeName(file)) return new Response('bad request', { status: 400 });

    const resolved = path.join(REF_ROOT, slug, file);
    if (!fs.existsSync(resolved)) {
      return new Response('not found', { status: 404 });
    }

    const ext = path.extname(file).toLowerCase();
    const mime = MIME[ext] ?? 'application/octet-stream';
    const buf = fs.readFileSync(resolved);
    return new Response(new Uint8Array(buf), {
      headers: {
        'Content-Type': mime,
        'Cache-Control': 'public, max-age=3600',
      },
    });
  } catch {
    return new Response('error', { status: 500 });
  }
};
