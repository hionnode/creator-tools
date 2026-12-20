import type { RoughCanvas } from 'roughjs/bin/canvas';
import type {
  BoxElement,
  CircleElement,
  TextElement,
  ArrowElement,
  LineElement,
  GroupElement,
  BulletListElement,
  MetricElement,
  DividerElement,
  DiagramElement,
} from '../types';
import { COLORS, ROUGH, TYPOGRAPHY, ARROW, ICON } from '../design-system';
import { wrapText } from '../layout-engine';
import { renderIcon as renderIconFromRegistry } from '../icon-renderer';
import type { IconElement } from '../types';

function getStrokeColor(accentColor?: string): string {
  return COLORS.accent[(accentColor || 'teal') as keyof typeof COLORS.accent] || COLORS.accent.teal;
}

function getFillColor(accentColor?: string): string {
  return COLORS.fill[(accentColor || 'teal') as keyof typeof COLORS.fill] || COLORS.fill.teal;
}

function getRoughFillStyle(fillStyle?: string): string {
  if (!fillStyle || fillStyle === 'none') return 'solid';
  return fillStyle;
}

export function renderBox(
  rc: RoughCanvas,
  ctx: CanvasRenderingContext2D,
  el: BoxElement,
): void {
  const stroke = getStrokeColor(el.accentColor);
  const fill = getFillColor(el.accentColor);

  const options: Record<string, unknown> = {
    stroke,
    strokeWidth: ROUGH.strokeWidth.emphasis,
    roughness: ROUGH.roughness,
    bowing: ROUGH.bowing,
    seed: ROUGH.seed,
  };

  if (el.fillStyle && el.fillStyle !== 'none') {
    options.fill = fill;
    options.fillStyle = getRoughFillStyle(el.fillStyle);
    options.fillWeight = ROUGH.fillWeight;
    options.hachureAngle = ROUGH.hachureAngle;
    options.hachureGap = ROUGH.hachureGap;
  }

  if (el.dashed) {
    options.strokeLineDash = [8, 6];
  }

  rc.rectangle(el.x, el.y, el.width, el.height, options);

  // Label
  if (el.label) {
    const fontSize = el.height > 80 ? TYPOGRAPHY.size.body : TYPOGRAPHY.size.caption;
    const lines = wrapText(ctx, el.label, el.width - 20, fontSize);
    ctx.font = `${TYPOGRAPHY.weight.semibold} ${fontSize}px ${TYPOGRAPHY.fontFamily.handDrawn}`;
    ctx.fillStyle = COLORS.text.primary;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';

    const lineHeight = fontSize * TYPOGRAPHY.lineHeight.normal;
    const totalHeight = lines.length * lineHeight;
    const startY = el.y + (el.height - totalHeight) / 2 + lineHeight / 2;

    for (let i = 0; i < lines.length; i++) {
      ctx.fillText(lines[i], el.x + el.width / 2, startY + i * lineHeight);
    }
  }

  // Sublabel
  if (el.sublabel) {
    const fontSize = TYPOGRAPHY.size.caption;
    ctx.font = `${TYPOGRAPHY.weight.regular} ${fontSize}px ${TYPOGRAPHY.fontFamily.handDrawn}`;
    ctx.fillStyle = COLORS.text.secondary;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';
    ctx.fillText(el.sublabel, el.x + el.width / 2, el.y + el.height + 4);
  }
}

export function renderCircle(
  rc: RoughCanvas,
  ctx: CanvasRenderingContext2D,
  el: CircleElement,
): void {
  const stroke = getStrokeColor(el.accentColor);
  const fill = getFillColor(el.accentColor);

  const options: Record<string, unknown> = {
    stroke,
    strokeWidth: ROUGH.strokeWidth.emphasis,
    roughness: ROUGH.roughness,
    bowing: ROUGH.bowing,
    seed: ROUGH.seed,
  };

  if (el.fillStyle && el.fillStyle !== 'none') {
    options.fill = fill;
    options.fillStyle = getRoughFillStyle(el.fillStyle);
    options.fillWeight = ROUGH.fillWeight;
    options.hachureAngle = ROUGH.hachureAngle;
    options.hachureGap = ROUGH.hachureGap;
  }

  const cx = el.x + el.diameter / 2;
  const cy = el.y + el.diameter / 2;
  rc.circle(cx, cy, el.diameter, options);

  if (el.label) {
    const fontSize = el.diameter > 80 ? TYPOGRAPHY.size.body : TYPOGRAPHY.size.caption;
    ctx.font = `${TYPOGRAPHY.weight.semibold} ${fontSize}px ${TYPOGRAPHY.fontFamily.handDrawn}`;
    ctx.fillStyle = COLORS.text.primary;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(el.label, cx, cy);
  }
}

export function renderText(
  ctx: CanvasRenderingContext2D,
  el: TextElement,
): void {
  const fontSize = TYPOGRAPHY.size[el.fontSize || 'body'];
  const weight = el.bold ? TYPOGRAPHY.weight.bold : TYPOGRAPHY.weight.regular;
  ctx.font = `${weight} ${fontSize}px ${TYPOGRAPHY.fontFamily.handDrawn}`;
  ctx.fillStyle = el.color || COLORS.text.primary;
  ctx.textAlign = el.align || 'left';
  ctx.textBaseline = 'top';

  const maxWidth = el.maxWidth || 900;
  const lines = wrapText(ctx, el.content, maxWidth, fontSize, TYPOGRAPHY.fontFamily.handDrawn, weight);
  const lineHeight = fontSize * TYPOGRAPHY.lineHeight.normal;

  for (let i = 0; i < lines.length; i++) {
    let drawX = el.x;
    if (el.align === 'center') drawX = el.x + maxWidth / 2;
    else if (el.align === 'right') drawX = el.x + maxWidth;
    ctx.fillText(lines[i], drawX, el.y + i * lineHeight);
  }
}

export function renderArrow(
  rc: RoughCanvas,
  ctx: CanvasRenderingContext2D,
  el: ArrowElement,
): void {
  const stroke = getStrokeColor(el.accentColor);
  const options: Record<string, unknown> = {
    stroke,
    strokeWidth: ARROW.strokeWidth,
    roughness: ROUGH.roughness,
    bowing: ROUGH.bowing,
    seed: ROUGH.seed,
  };

  if (el.dashed) {
    options.strokeLineDash = [8, 6];
  }

  if (el.curved) {
    // Compute a midpoint offset perpendicular to the line
    const mx = (el.x + el.toX) / 2;
    const my = (el.y + el.toY) / 2;
    const dx = el.toX - el.x;
    const dy = el.toY - el.y;
    const len = Math.sqrt(dx * dx + dy * dy);
    const offset = len * 0.2;
    const cpX = mx - (dy / len) * offset;
    const cpY = my + (dx / len) * offset;
    rc.curve(
      [[el.x, el.y], [cpX, cpY], [el.toX, el.toY]],
      options,
    );
  } else {
    rc.line(el.x, el.y, el.toX, el.toY, options);
  }

  // Arrowhead
  const angle = Math.atan2(el.toY - el.y, el.toX - el.x);
  const hl = ARROW.headLength;
  const ha = ARROW.headAngle;
  rc.polygon(
    [
      [el.toX, el.toY],
      [el.toX - hl * Math.cos(angle - ha), el.toY - hl * Math.sin(angle - ha)],
      [el.toX - hl * Math.cos(angle + ha), el.toY - hl * Math.sin(angle + ha)],
    ],
    { stroke, fill: stroke, fillStyle: 'solid', strokeWidth: 1.5, roughness: 0.3, seed: ROUGH.seed },
  );

  // Bidirectional arrowhead at start
  if (el.bidirectional) {
    const rAngle = angle + Math.PI;
    rc.polygon(
      [
        [el.x, el.y],
        [el.x - hl * Math.cos(rAngle - ha), el.y - hl * Math.sin(rAngle - ha)],
        [el.x - hl * Math.cos(rAngle + ha), el.y - hl * Math.sin(rAngle + ha)],
      ],
      { stroke, fill: stroke, fillStyle: 'solid', strokeWidth: 1.5, roughness: 0.3, seed: ROUGH.seed },
    );
  }

  // Label
  if (el.label) {
    const mx = (el.x + el.toX) / 2;
    const my = (el.y + el.toY) / 2;
    ctx.font = `${TYPOGRAPHY.weight.regular} ${TYPOGRAPHY.size.caption}px ${TYPOGRAPHY.fontFamily.handDrawn}`;
    ctx.fillStyle = COLORS.text.secondary;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'bottom';
    ctx.fillText(el.label, mx, my - 8);
  }
}

export function renderLine(
  rc: RoughCanvas,
  el: LineElement,
): void {
  const stroke = getStrokeColor(el.accentColor);
  const options: Record<string, unknown> = {
    stroke,
    strokeWidth: ROUGH.strokeWidth.default,
    roughness: ROUGH.roughness,
    seed: ROUGH.seed,
  };

  if (el.dashed) {
    options.strokeLineDash = [8, 6];
  }

  rc.line(el.x, el.y, el.toX, el.toY, options);
}

export function renderGroup(
  rc: RoughCanvas,
  ctx: CanvasRenderingContext2D,
  el: GroupElement,
): void {
  // Draw bounding box
  rc.rectangle(el.x, el.y, el.width, el.height, {
    stroke: getStrokeColor(el.accentColor),
    strokeWidth: ROUGH.strokeWidth.subtle,
    roughness: ROUGH.roughness,
    fill: 'none',
    strokeLineDash: el.dashed !== false ? [8, 6] : undefined,
    seed: ROUGH.seed,
  });

  // Group label
  if (el.label) {
    ctx.font = `${TYPOGRAPHY.weight.semibold} ${TYPOGRAPHY.size.caption}px ${TYPOGRAPHY.fontFamily.handDrawn}`;
    ctx.fillStyle = COLORS.text.secondary;
    ctx.textAlign = 'left';
    ctx.textBaseline = 'bottom';
    ctx.fillText(el.label, el.x + 10, el.y - 4);
  }

  // Render children
  for (const child of el.children) {
    renderElement(rc, ctx, child);
  }
}

export function renderBulletList(
  rc: RoughCanvas,
  ctx: CanvasRenderingContext2D,
  el: BulletListElement,
): void {
  const spacing = el.spacing || 56;
  const bulletSize = 10;

  for (let i = 0; i < el.items.length; i++) {
    const item = el.items[i];
    const itemY = el.y + i * spacing;
    const color = getStrokeColor(item.accentColor);

    if (item.icon) {
      // Render icon as bullet
      renderIconFromRegistry(rc, ctx, {
        id: `${el.id}-bullet-${i}`,
        type: 'icon',
        name: item.icon,
        x: el.x,
        y: itemY - ICON.small / 2 + 10,
        size: 'small',
        accentColor: item.accentColor,
      });
      ctx.font = `${TYPOGRAPHY.weight.regular} ${TYPOGRAPHY.size.body}px ${TYPOGRAPHY.fontFamily.handDrawn}`;
      ctx.fillStyle = COLORS.text.primary;
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      ctx.fillText(item.text, el.x + ICON.small + 16, itemY + 10);
    } else if (item.checked !== undefined) {
      // Checkbox
      rc.rectangle(el.x, itemY, 28, 28, {
        stroke: color,
        strokeWidth: 2,
        roughness: ROUGH.roughness,
        fill: item.checked ? color : 'none',
        fillStyle: 'solid',
        seed: ROUGH.seed + i,
      });
      if (item.checked) {
        rc.line(el.x + 5, itemY + 14, el.x + 11, itemY + 22, {
          stroke: COLORS.text.primary, strokeWidth: 2.5, roughness: 0.4, seed: ROUGH.seed,
        });
        rc.line(el.x + 11, itemY + 22, el.x + 23, itemY + 6, {
          stroke: COLORS.text.primary, strokeWidth: 2.5, roughness: 0.4, seed: ROUGH.seed,
        });
      }
      ctx.font = `${TYPOGRAPHY.weight.regular} ${TYPOGRAPHY.size.body}px ${TYPOGRAPHY.fontFamily.handDrawn}`;
      ctx.fillStyle = COLORS.text.primary;
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      ctx.fillText(item.text, el.x + 44, itemY + 14);
    } else {
      // Simple bullet
      rc.circle(el.x + bulletSize / 2, itemY + 12, bulletSize, {
        stroke: color,
        fill: color,
        fillStyle: 'solid',
        strokeWidth: 1,
        roughness: 0.5,
        seed: ROUGH.seed + i,
      });
      ctx.font = `${TYPOGRAPHY.weight.regular} ${TYPOGRAPHY.size.body}px ${TYPOGRAPHY.fontFamily.handDrawn}`;
      ctx.fillStyle = COLORS.text.primary;
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      ctx.fillText(item.text, el.x + bulletSize + 16, itemY + 12);
    }
  }
}

export function renderMetric(
  rc: RoughCanvas,
  ctx: CanvasRenderingContext2D,
  el: MetricElement,
): void {
  const color = getStrokeColor(el.accentColor);

  // Big number
  ctx.font = `${TYPOGRAPHY.weight.bold} ${TYPOGRAPHY.size.heroTitle}px ${TYPOGRAPHY.fontFamily.handDrawn}`;
  ctx.fillStyle = color;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(el.value, el.x, el.y);

  // Label below
  ctx.font = `${TYPOGRAPHY.weight.regular} ${TYPOGRAPHY.size.body}px ${TYPOGRAPHY.fontFamily.handDrawn}`;
  ctx.fillStyle = COLORS.text.secondary;
  ctx.textBaseline = 'top';
  ctx.fillText(el.label, el.x, el.y + 50);
}

export function renderDivider(
  rc: RoughCanvas,
  el: DividerElement,
): void {
  const stroke = getStrokeColor(el.accentColor);
  const options: Record<string, unknown> = {
    stroke,
    strokeWidth: ROUGH.strokeWidth.subtle,
    roughness: ROUGH.roughness,
    seed: ROUGH.seed,
  };

  if (el.style === 'dashed') {
    options.strokeLineDash = [12, 8];
  } else if (el.style === 'dotted') {
    options.strokeLineDash = [3, 6];
  }

  rc.line(el.x, el.y, el.x + el.width, el.y, options);
}

export function renderElement(
  rc: RoughCanvas,
  ctx: CanvasRenderingContext2D,
  element: DiagramElement,
): void {
  switch (element.type) {
    case 'box':
      renderBox(rc, ctx, element);
      break;
    case 'circle':
      renderCircle(rc, ctx, element);
      break;
    case 'text':
      renderText(ctx, element);
      break;
    case 'arrow':
      renderArrow(rc, ctx, element);
      break;
    case 'line':
      renderLine(rc, element);
      break;
    case 'icon':
      renderIconFromRegistry(rc, ctx, element as IconElement);
      break;
    case 'group':
      renderGroup(rc, ctx, element);
      break;
    case 'bulletList':
      renderBulletList(rc, ctx, element);
      break;
    case 'metric':
      renderMetric(rc, ctx, element);
      break;
    case 'divider':
      renderDivider(rc, element);
      break;
  }
}
