import { useState } from 'react';
import { exportAsPdf, exportAsPngZip } from '@lib/export';

interface ExportControlsProps {
  canvases: HTMLCanvasElement[];
  topic: string;
}

export default function ExportControls({ canvases, topic }: ExportControlsProps) {
  const [exporting, setExporting] = useState<'pdf' | 'png' | null>(null);

  const handlePdfExport = async () => {
    setExporting('pdf');
    try {
      await exportAsPdf(canvases, `${topic.replace(/\s+/g, '-').toLowerCase()}-carousel.pdf`);
    } finally {
      setExporting(null);
    }
  };

  const handlePngExport = async () => {
    setExporting('png');
    try {
      await exportAsPngZip(canvases, topic);
    } finally {
      setExporting(null);
    }
  };

  return (
    <div className="flex gap-2">
      <button onClick={handlePdfExport} disabled={canvases.length === 0 || exporting !== null} className="flex-1 py-2.5 rounded-lg text-sm font-medium transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed bg-cyan-600 hover:bg-cyan-500 text-white">
        {exporting === 'pdf' ? 'Exporting...' : 'Export PDF'}
      </button>
      <button onClick={handlePngExport} disabled={canvases.length === 0 || exporting !== null} className="flex-1 py-2.5 rounded-lg text-sm font-medium transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed bg-gray-700 hover:bg-gray-600 text-gray-200">
        {exporting === 'png' ? 'Exporting...' : 'Export PNGs'}
      </button>
    </div>
  );
}
