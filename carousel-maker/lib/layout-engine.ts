import { GRID, SAFE_ZONE, SLIDE, TYPOGRAPHY } from './design-system';

export function gridSnap(value: number): number {
  return Math.round(value / GRID.unit) * GRID.unit;
}

export function clampToSafeZone(
  x: number,
  y: number,
  width: number,
  height: number,
): { x: number; y: number } {
  return {
    x: Math.max(SAFE_ZONE.left, Math.min(x, SLIDE.width - SAFE_ZONE.right - width)),
    y: Math.max(SAFE_ZONE.top, Math.min(y, SLIDE.height - SAFE_ZONE.bottom - height)),
  };
}

export function distributeHorizontal(
  count: number,
  availableWidth: number,
  elementWidth: number,
  startX: number,
): number[] {
  if (count <= 1) return [startX + (availableWidth - elementWidth) / 2];
  const gap = (availableWidth - count * elementWidth) / (count - 1);
  return Array.from({ length: count }, (_, i) => startX + i * (elementWidth + gap));
}

export function distributeVertical(
  count: number,
  availableHeight: number,
  elementHeight: number,
  startY: number,
): number[] {
  if (count <= 1) return [startY + (availableHeight - elementHeight) / 2];
  const gap = (availableHeight - count * elementHeight) / (count - 1);
  return Array.from({ length: count }, (_, i) => startY + i * (elementHeight + gap));
}

export function wrapText(
  ctx: CanvasRenderingContext2D,
  text: string,
  maxWidth: number,
  fontSize: number,
  fontFamily: string = TYPOGRAPHY.fontFamily.handDrawn,
  fontWeight: string = TYPOGRAPHY.weight.regular,
): string[] {
  ctx.font = `${fontWeight} ${fontSize}px ${fontFamily}`;
  const words = text.split(' ');
  const lines: string[] = [];
  let currentLine = '';

  for (const word of words) {
    const testLine = currentLine ? `${currentLine} ${word}` : word;
    const metrics = ctx.measureText(testLine);
    if (metrics.width > maxWidth && currentLine) {
      lines.push(currentLine);
      currentLine = word;
    } else {
      currentLine = testLine;
    }
  }
  if (currentLine) lines.push(currentLine);
  return lines;
}

export function getTextHeight(
  lines: number,
  fontSize: number,
  lineHeight: number,
): number {
  return lines * fontSize * lineHeight;
}
