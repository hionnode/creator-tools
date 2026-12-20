import type { RoughCanvas } from 'roughjs/bin/canvas';
import type { IconElement } from './types';
import { ICON_REGISTRY } from './icons';
import { COLORS, ICON, TYPOGRAPHY, ROUGH } from './design-system';

/**
 * Transform an SVG path string by scaling and translating all coordinates.
 * Handles M, L, Q, A, Z commands (the set we use in icon definitions).
 */
function transformSvgPath(
  path: string,
  tx: number,
  ty: number,
  sx: number,
  sy: number,
): string {
  return path.replace(
    /([MLQCAZ])\s*([\d\s.,e+-]*)/gi,
    (_, cmd: string, coords: string) => {
      const upper = cmd.toUpperCase();
      if (upper === 'Z') return 'Z';

      const nums = coords.trim().split(/[\s,]+/).map(Number);

      if (upper === 'A') {
        // Arc: rx ry x-rotation large-arc-flag sweep-flag x y
        // Transform rx, ry (scale) and final x, y (scale + translate)
        const transformed: number[] = [];
        for (let i = 0; i < nums.length; i += 7) {
          transformed.push(
            nums[i] * sx,       // rx
            nums[i + 1] * sy,   // ry
            nums[i + 2],        // x-rotation (unchanged)
            nums[i + 3],        // large-arc-flag
            nums[i + 4],        // sweep-flag
            nums[i + 5] * sx + tx, // x
            nums[i + 6] * sy + ty, // y
          );
        }
        return `${cmd} ${transformed.join(' ')}`;
      }

      // M, L, Q, C: pairs of x,y coordinates
      const transformed: number[] = [];
      for (let i = 0; i < nums.length; i += 2) {
        transformed.push(nums[i] * sx + tx, nums[i + 1] * sy + ty);
      }
      return `${cmd} ${transformed.join(' ')}`;
    },
  );
}

export function renderIcon(
  rc: RoughCanvas,
  ctx: CanvasRenderingContext2D,
  element: IconElement,
): void {
  const def = ICON_REGISTRY[element.name];
  if (!def) {
    // Fallback: draw a question mark circle
    rc.circle(element.x + 30, element.y + 30, 60, {
      stroke: COLORS.text.muted,
      strokeWidth: ICON.strokeWidth,
      roughness: ICON.roughness,
      fill: 'none',
    });
    ctx.font = `${TYPOGRAPHY.weight.bold} 32px ${TYPOGRAPHY.fontFamily.handDrawn}`;
    ctx.fillStyle = COLORS.text.muted;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText('?', element.x + 30, element.y + 30);
    return;
  }

  const size = ICON[element.size || 'medium'];
  const sx = size / def.viewBox.width;
  const sy = size / def.viewBox.height;
  const accentColor = element.accentColor || 'teal';

  for (const pathStr of def.paths) {
    const transformed = transformSvgPath(pathStr, element.x, element.y, sx, sy);
    rc.path(transformed, {
      stroke: COLORS.accent[accentColor],
      strokeWidth: ICON.strokeWidth,
      roughness: ICON.roughness,
      fill: 'none',
      seed: ROUGH.seed,
    });
  }

  // Draw label below icon
  if (element.label) {
    ctx.font = `${TYPOGRAPHY.weight.regular} ${TYPOGRAPHY.size.iconLabel}px ${TYPOGRAPHY.fontFamily.handDrawn}`;
    ctx.fillStyle = COLORS.text.secondary;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';
    ctx.fillText(element.label, element.x + size / 2, element.y + size + 8);
  }
}
