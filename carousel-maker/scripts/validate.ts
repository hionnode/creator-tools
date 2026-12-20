/**
 * Slide validation script.
 * Renders all slides server-side via node-canvas + rough.js,
 * saves PNGs to previews/, and runs layout checks.
 *
 * Usage: pnpm validate [carousel-slug]
 * If no slug given, validates the most recently modified carousel.
 */

import { createCanvas, registerFont } from 'canvas';
import fs from 'fs';
import path from 'path';
import rough from 'roughjs';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '..');
const CAROUSELS_DIR = path.join(ROOT, 'carousels');
const PREVIEWS_DIR = path.join(ROOT, 'previews');
const FONTS_DIR = path.join(ROOT, 'public', 'fonts');

// Register fonts for node-canvas (must happen before any canvas text operations)
registerFont(path.join(FONTS_DIR, 'Caveat-Regular.ttf'), { family: 'Caveat' });
registerFont(path.join(FONTS_DIR, 'Caveat-Bold.ttf'), { family: 'Caveat', weight: 'bold' });

// Import our lib modules (they use relative imports internally, so they work)
import { SLIDE, SAFE_ZONE, COLORS, TYPOGRAPHY, FURNITURE, ROUGH } from '../lib/design-system.js';
import { renderElement } from '../lib/render/primitives.js';
import type { Slide, CarouselData, DiagramElement } from '../lib/types.js';

// We can't use lib/renderer.ts directly because it imports rough at module level
// and calls rough.canvas() which needs a real canvas. So we inline the render function here.
function renderSlide(slide: Slide, canvas: any, totalSlides: number): void {
  canvas.width = SLIDE.width;
  canvas.height = SLIDE.height;

  const ctx = canvas.getContext('2d')!;
  const rc = rough.canvas(canvas);

  // Background
  ctx.fillStyle = COLORS.bg.primary;
  ctx.fillRect(0, 0, SLIDE.width, SLIDE.height);

  // Border
  rc.rectangle(12, 12, SLIDE.width - 24, SLIDE.height - 24, {
    stroke: '#2a2a4e',
    strokeWidth: 1.5,
    roughness: 0.4,
    fill: 'none',
    seed: ROUGH.seed,
  });

  // Slide number
  if (slide.vizType !== 'title') {
    ctx.font = `${TYPOGRAPHY.weight.regular} ${FURNITURE.slideNumber.fontSize}px ${TYPOGRAPHY.fontFamily.handDrawn}`;
    ctx.fillStyle = COLORS.slideNumber;
    ctx.textAlign = 'right';
    ctx.textBaseline = 'top';
    ctx.fillText(`${slide.slideNumber}/${totalSlides}`, FURNITURE.slideNumber.x, FURNITURE.slideNumber.y);
  }

  // Progress dots
  if (slide.vizType !== 'title') {
    const { y, dotRadius, dotGap } = FURNITURE.progressDots;
    const totalWidth = totalSlides * dotRadius * 2 + (totalSlides - 1) * dotGap;
    const startX = (SLIDE.width - totalWidth) / 2;
    for (let i = 1; i <= totalSlides; i++) {
      const cx = startX + (i - 1) * (dotRadius * 2 + dotGap) + dotRadius;
      const isActive = i === slide.slideNumber;
      rc.circle(cx, y, dotRadius * 2, {
        stroke: isActive ? COLORS.progressDotActive : COLORS.progressDot,
        fill: isActive ? COLORS.progressDotActive : COLORS.progressDot,
        fillStyle: 'solid',
        strokeWidth: 1,
        roughness: 0.3,
        seed: ROUGH.seed + i,
      });
    }
  }

  // Title bar
  if (slide.title && slide.vizType !== 'title' && slide.vizType !== 'cta') {
    const { y: ty, underlineGap, underlineWidth } = FURNITURE.titleBar;
    const fontSize = TYPOGRAPHY.size.slideTitle;
    ctx.font = `${TYPOGRAPHY.weight.bold} ${fontSize}px ${TYPOGRAPHY.fontFamily.handDrawn}`;
    ctx.fillStyle = COLORS.text.primary;
    ctx.textAlign = 'left';
    ctx.textBaseline = 'top';
    ctx.fillText(slide.title, SAFE_ZONE.left, ty);

    const stroke = COLORS.accent[(slide.accentColor || 'teal') as keyof typeof COLORS.accent] || COLORS.accent.teal;
    rc.line(SAFE_ZONE.left, ty + fontSize + underlineGap, SAFE_ZONE.left + underlineWidth, ty + fontSize + underlineGap, {
      stroke,
      strokeWidth: ROUGH.strokeWidth.major,
      roughness: 0.6,
      seed: ROUGH.seed,
    });
  }

  // Elements
  for (const element of slide.elements) {
    try {
      renderElement(rc, ctx, element);
    } catch (err) {
      console.error(`  Error rendering element ${element.id}:`, err);
    }
  }
}

// ---- Validation checks ----

interface ValidationIssue {
  slide: number;
  severity: 'error' | 'warning';
  message: string;
}

function validateSlideLayout(slide: Slide): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  const sn = slide.slideNumber;

  // Check elements are within safe zone
  for (const el of slide.elements) {
    if (el.x < SAFE_ZONE.left - 10) {
      issues.push({ slide: sn, severity: 'warning', message: `${el.id}: x=${el.x} is left of safe zone (${SAFE_ZONE.left})` });
    }
    if (el.x > SLIDE.width - SAFE_ZONE.right + 10) {
      issues.push({ slide: sn, severity: 'warning', message: `${el.id}: x=${el.x} exceeds right safe zone (${SLIDE.width - SAFE_ZONE.right})` });
    }
    if (el.y > SLIDE.height - SAFE_ZONE.bottom + 10) {
      issues.push({ slide: sn, severity: 'error', message: `${el.id}: y=${el.y} exceeds bottom safe zone (${SLIDE.height - SAFE_ZONE.bottom})` });
    }
  }

  // Check vertical distribution — are elements crammed in top half?
  const yPositions = slide.elements.map((el) => el.y);
  if (yPositions.length > 2) {
    const midY = SLIDE.height / 2;
    const topCount = yPositions.filter((y) => y < midY).length;
    const ratio = topCount / yPositions.length;
    if (ratio > 0.8) {
      issues.push({ slide: sn, severity: 'warning', message: `${Math.round(ratio * 100)}% of elements in top half — content may be crammed` });
    }
  }

  // Check for potential overlaps (approximate — based on y proximity)
  const textElements = slide.elements.filter((el) => el.type === 'text');
  for (let i = 0; i < textElements.length; i++) {
    for (let j = i + 1; j < textElements.length; j++) {
      const a = textElements[i];
      const b = textElements[j];
      const aHeight = estimateTextHeight(a);
      if (a.y + aHeight > b.y && Math.abs(a.x - b.x) < 200) {
        issues.push({ slide: sn, severity: 'warning', message: `${a.id} (y=${a.y}, ~${aHeight}px tall) may overlap ${b.id} (y=${b.y})` });
      }
    }
  }

  return issues;
}

function estimateTextHeight(el: DiagramElement): number {
  if (el.type !== 'text') return 0;
  const fontSize = TYPOGRAPHY.size[el.fontSize || 'body'];
  const lineHeight = fontSize * TYPOGRAPHY.lineHeight.normal;
  const maxWidth = el.maxWidth || 900;
  // Rough estimate: ~10 chars per 100px at body size
  const charsPerLine = Math.floor(maxWidth / (fontSize * 0.55));
  const lines = Math.ceil(el.content.length / charsPerLine);
  return lines * lineHeight;
}

function validateRenderedSlide(canvas: any, slideNum: number): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  const ctx = canvas.getContext('2d');
  const imageData = ctx.getImageData(0, 0, SLIDE.width, SLIDE.height);
  const pixels = imageData.data;

  // Count non-background pixels in each half
  const bgR = 0x1a, bgG = 0x1a, bgB = 0x2e;
  let topContent = 0;
  let bottomContent = 0;
  const midY = SLIDE.height / 2;
  const sampleStep = 4; // sample every 4th pixel for speed

  for (let y = 0; y < SLIDE.height; y += sampleStep) {
    for (let x = 0; x < SLIDE.width; x += sampleStep) {
      const idx = (y * SLIDE.width + x) * 4;
      const r = pixels[idx], g = pixels[idx + 1], b = pixels[idx + 2];
      // Is this pixel significantly different from background?
      if (Math.abs(r - bgR) > 20 || Math.abs(g - bgG) > 20 || Math.abs(b - bgB) > 20) {
        if (y < midY) topContent++;
        else bottomContent++;
      }
    }
  }

  const total = topContent + bottomContent;
  if (total > 0) {
    const topRatio = topContent / total;
    if (topRatio > 0.85) {
      issues.push({ slide: slideNum, severity: 'warning', message: `Pixel analysis: ${Math.round(topRatio * 100)}% of content pixels in top half` });
    }
  }

  // Check if slide is mostly empty (render failure)
  const totalPixels = (SLIDE.width / sampleStep) * (SLIDE.height / sampleStep);
  const contentRatio = total / totalPixels;
  if (contentRatio < 0.02) {
    issues.push({ slide: slideNum, severity: 'error', message: `Slide appears mostly empty (${Math.round(contentRatio * 100)}% content pixels) — rendering may have failed` });
  }

  return issues;
}

// ---- Main ----

async function main() {
  const slug = process.argv[2];

  // Find carousel to validate
  let jsonPath: string;
  if (slug) {
    jsonPath = path.join(CAROUSELS_DIR, `${slug}.json`);
  } else {
    // Find most recently modified
    const files = fs.readdirSync(CAROUSELS_DIR)
      .filter((f) => f.endsWith('.json'))
      .map((f) => ({ name: f, mtime: fs.statSync(path.join(CAROUSELS_DIR, f)).mtime }))
      .sort((a, b) => b.mtime.getTime() - a.mtime.getTime());
    if (files.length === 0) {
      console.error('No carousel JSON files found in carousels/');
      process.exit(1);
    }
    jsonPath = path.join(CAROUSELS_DIR, files[0].name);
  }

  console.log(`Validating: ${path.basename(jsonPath)}`);
  const data: CarouselData = JSON.parse(fs.readFileSync(jsonPath, 'utf-8'));
  console.log(`Topic: ${data.topic}`);
  console.log(`Slides: ${data.slides.length}\n`);

  // Ensure previews dir exists
  if (!fs.existsSync(PREVIEWS_DIR)) fs.mkdirSync(PREVIEWS_DIR, { recursive: true });

  const allIssues: ValidationIssue[] = [];

  for (const slide of data.slides) {
    const canvas = createCanvas(SLIDE.width, SLIDE.height);

    try {
      renderSlide(slide, canvas, data.slides.length);
    } catch (err) {
      allIssues.push({ slide: slide.slideNumber, severity: 'error', message: `Render crashed: ${err}` });
      continue;
    }

    // Save PNG
    const pngPath = path.join(PREVIEWS_DIR, `slide-${String(slide.slideNumber).padStart(2, '0')}.png`);
    const buffer = canvas.toBuffer('image/png');
    fs.writeFileSync(pngPath, buffer);
    console.log(`  Slide ${slide.slideNumber}: ${slide.title} → ${path.basename(pngPath)} (${Math.round(buffer.length / 1024)}KB)`);

    // Run checks
    const layoutIssues = validateSlideLayout(slide);
    const pixelIssues = validateRenderedSlide(canvas, slide.slideNumber);
    allIssues.push(...layoutIssues, ...pixelIssues);
  }

  // Report
  console.log('\n--- Validation Report ---');
  if (allIssues.length === 0) {
    console.log('All slides passed validation.');
  } else {
    const errors = allIssues.filter((i) => i.severity === 'error');
    const warnings = allIssues.filter((i) => i.severity === 'warning');

    if (errors.length > 0) {
      console.log(`\nErrors (${errors.length}):`);
      for (const issue of errors) {
        console.log(`  Slide ${issue.slide}: ${issue.message}`);
      }
    }
    if (warnings.length > 0) {
      console.log(`\nWarnings (${warnings.length}):`);
      for (const issue of warnings) {
        console.log(`  Slide ${issue.slide}: ${issue.message}`);
      }
    }
  }

  console.log(`\nPNGs saved to: ${PREVIEWS_DIR}/`);

  // Exit with error code if there are errors
  const hasErrors = allIssues.some((i) => i.severity === 'error');
  process.exit(hasErrors ? 1 : 0);
}

main().catch((err) => {
  console.error('Validation failed:', err);
  process.exit(1);
});
