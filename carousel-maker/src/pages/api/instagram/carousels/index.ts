import type { APIRoute } from 'astro';
import fs from 'fs';
import path from 'path';

const DIR = path.join(process.cwd(), 'instagram', 'carousels');

export const GET: APIRoute = async () => {
  try {
    if (!fs.existsSync(DIR)) {
      return new Response(JSON.stringify([]), {
        headers: { 'Content-Type': 'application/json' },
      });
    }

    const files = fs
      .readdirSync(DIR)
      .filter((f) => f.endsWith('.json'))
      .map((f) => {
        const filePath = path.join(DIR, f);
        const stat = fs.statSync(filePath);
        const slug = f.replace('.json', '');

        let topic = slug;
        let themeSlug = '_default';
        let format = 'portrait';
        try {
          const data = JSON.parse(fs.readFileSync(filePath, 'utf-8'));
          topic = data.topic || slug;
          themeSlug = data.themeSlug || '_default';
          format = data.format || 'portrait';
        } catch {
          // ignore bad JSON — still list the file
        }

        return {
          slug,
          topic,
          themeSlug,
          format,
          filename: f,
          modifiedAt: stat.mtime.toISOString(),
        };
      })
      .sort((a, b) => new Date(b.modifiedAt).getTime() - new Date(a.modifiedAt).getTime());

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
