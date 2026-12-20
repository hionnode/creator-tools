import { useState } from 'react';

interface PostPreviewProps {
  post: string;
  hashtags: string[];
}

export default function PostPreview({ post, hashtags }: PostPreviewProps) {
  const [copied, setCopied] = useState(false);
  const fullText = `${post}\n\n${hashtags.map((h) => (h.startsWith('#') ? h : `#${h}`)).join(' ')}`;
  const charCount = fullText.length;

  const handleCopy = async () => {
    await navigator.clipboard.writeText(fullText);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-medium text-gray-300">LinkedIn Post</h3>
        <span className={`text-xs px-2 py-0.5 rounded ${charCount > 3000 ? 'bg-red-900 text-red-300' : 'bg-gray-800 text-gray-400'}`}>
          {charCount} chars
        </span>
      </div>
      <div className="bg-gray-900 border border-gray-800 rounded-lg p-4 text-sm whitespace-pre-wrap text-gray-200 max-h-80 overflow-y-auto leading-relaxed">
        {post}
        {hashtags.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {hashtags.map((tag, i) => (
              <span key={i} className="text-cyan-400 text-xs">{tag.startsWith('#') ? tag : `#${tag}`}</span>
            ))}
          </div>
        )}
      </div>
      <button onClick={handleCopy} className="w-full py-2 rounded-lg text-sm font-medium transition-colors cursor-pointer bg-gray-800 hover:bg-gray-700 text-gray-200">
        {copied ? 'Copied!' : 'Copy Post Text'}
      </button>
    </div>
  );
}
