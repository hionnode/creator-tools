import { jsPDF } from 'jspdf';
import JSZip from 'jszip';
import { SLIDE } from './design-system';

export async function exportAsPdf(
  canvases: HTMLCanvasElement[],
  filename: string = 'carousel.pdf',
): Promise<void> {
  const pdf = new jsPDF({
    orientation: 'portrait',
    unit: 'px',
    format: [SLIDE.width, SLIDE.height],
    hotfixes: ['px_scaling'],
  });

  for (let i = 0; i < canvases.length; i++) {
    if (i > 0) pdf.addPage([SLIDE.width, SLIDE.height], 'portrait');
    const imgData = canvases[i].toDataURL('image/png', 1.0);
    pdf.addImage(imgData, 'PNG', 0, 0, SLIDE.width, SLIDE.height);
  }

  pdf.save(filename);
}

export async function exportAsPngZip(
  canvases: HTMLCanvasElement[],
  topic: string,
): Promise<void> {
  const zip = new JSZip();

  for (let i = 0; i < canvases.length; i++) {
    const dataUrl = canvases[i].toDataURL('image/png', 1.0);
    const base64 = dataUrl.split(',')[1];
    zip.file(`slide-${String(i + 1).padStart(2, '0')}.png`, base64, {
      base64: true,
    });
  }

  const blob = await zip.generateAsync({ type: 'blob' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `${topic.replace(/\s+/g, '-').toLowerCase()}-carousel.zip`;
  a.click();
  URL.revokeObjectURL(url);
}
