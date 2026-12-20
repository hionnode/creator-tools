import type { APIRoute } from 'astro';
import fs from 'fs';
import path from 'path';

const CAROUSELS_DIR = path.join(process.cwd(), 'carousels');

export const GET: APIRoute = async () => {
  try {
    if (!fs.existsSync(CAROUSELS_DIR)) {
      return new Response(JSON.stringify([]), { headers: { 'Content-Type': 'application/json' } });
    }

    const files = fs.readdirSync(CAROUSELS_DIR)
      .filter((f) => f.endsWith('.json'))
      .map((f) => {
        const filePath = path.join(CAROUSELS_DIR, f);
        const stat = fs.statSync(filePath);
        const slug = f.replace('.json', '');

        let topic = slug;
        try {
          const data = JSON.parse(fs.readFileSync(filePath, 'utf-8'));
          topic = data.topic || slug;
        } catch {
          // ignore
        }

        return { slug, topic, filename: f, modifiedAt: stat.mtime.toISOString() };
      })
      .sort((a, b) => new Date(b.modifiedAt).getTime() - new Date(a.modifiedAt).getTime());

    return new Response(JSON.stringify(files), { headers: { 'Content-Type': 'application/json' } });
  } catch {
    return new Response(JSON.stringify([]), { status: 500, headers: { 'Content-Type': 'application/json' } });
  }
};
