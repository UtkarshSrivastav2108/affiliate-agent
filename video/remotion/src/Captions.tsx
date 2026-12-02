import React from 'react';
import { useCurrentFrame } from 'remotion';
import { FONT, type Theme } from './theme';

// Word-by-word captions. Timing is spread across the line in proportion to word length,
// which tracks speech closely enough for sentences this short.
export const Captions: React.FC<{ text: string; t: Theme; duration: number }> = ({ text, t, duration }) => {
  const frame = useCurrentFrame();
  const words = text.split(/\s+/).filter(Boolean);
  const weights = words.map((w) => w.length + 2);
  const total = weights.reduce((a, b) => a + b, 0);
  const speak = Math.max(1, duration - 6);
  let acc = 0;
  const ends = weights.map((w) => (acc += (w / total) * speak));
  const active = Math.max(0, ends.findIndex((e) => frame < e));
  const idx = ends.every((e) => frame >= e) ? words.length - 1 : active;
  // Show the words three at a time so the block stays on one or two lines.
  const group = Math.floor(idx / 3);
  const shown = words.slice(group * 3, group * 3 + 3);
  return (
    <div style={{ position: 'absolute', left: 70, right: 70, bottom: 300, textAlign: 'center', fontFamily: FONT, fontWeight: 900, fontSize: 76, lineHeight: 1.3, letterSpacing: 0 }}>
      {shown.map((w, i) => {
        const on = group * 3 + i === idx;
        return (
          <span key={i} style={{ display: 'inline-block', margin: '0 16px', color: on ? t.captionHi : t.caption,
            WebkitTextStroke: `12px ${t.captionStroke}`, paintOrder: 'stroke fill', textShadow: `0 8px 0 ${t.captionStroke}` }}>
            {w}
          </span>
        );
      })}
    </div>
  );
};
