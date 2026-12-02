import React from 'react';
import { Composition } from 'remotion';
import { Product } from './Product';
import type { Episode } from './types';

const fallback = (text: string) => Math.ceil((Math.max(1.6, text.split(/\s+/).length * 0.36 + 0.35) + 0.18) * 30);

// Shown in Remotion Studio when no --props file is given.
const sample: Episode = {
  id: 'p00', n: 0, title: 'Sample', fps: 30, width: 1080, height: 1920,
  style: { world: 'box-world', palette: 'bhakti', structure: 'straight' }, music: null, voice: null,
  bg: null, product: null, box: [60, 400, 1020, 1400], similar: 'मिलता-जुलता उत्पाद', disclosure: '#ad',
  lines: [
    { text: 'पूजा के लिए अच्छी अगरबत्ती ढूंढ रहे हैं?', visual: { type: 'photo', headline: 'पूजा के लिए अच्छी अगरबत्ती ढूंढ रहे हैं?' } },
    { text: 'यह अगरबत्ती अमेज़न पर उपलब्ध है।', visual: { type: 'box', label: 'अगरबत्ती', sub: 'अमेज़न पर उपलब्ध', photo: true } },
    { text: 'यह पूजा और घर में खुशबू के लिए लिया जाता है।', visual: { type: 'list', items: ['पूजा के लिए', 'घर में खुशबू', 'कम धुआँ'] } },
    { text: 'लिंक चैनल प्रोफाइल में है।', visual: { type: 'outro', headline: 'लिंक प्रोफाइल में 👆', photo: true } },
  ],
};

export const Root: React.FC = () => (
  <Composition
    id="Product"
    component={Product as unknown as React.FC<Record<string, unknown>>}
    defaultProps={sample as unknown as Record<string, unknown>}
    fps={30} width={1080} height={1920} durationInFrames={300}
    calculateMetadata={({ props }) => {
      const ep = props as unknown as Episode;
      const total = ep.lines.reduce((s, l) => s + (l.durationInFrames ?? fallback(l.text)), 0);
      return { durationInFrames: Math.max(30, total), fps: ep.fps || 30, width: ep.width || 1080, height: ep.height || 1920 };
    }}
  />
);
