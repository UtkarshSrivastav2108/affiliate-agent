// Animated Hindi product Short: the owner's Content Agent "box world" scenes + our product rules.
// Photo scenes (hook and outro) show the product photo in the product area, untouched at frame 0 (the thumbnail and
// video_render.first_frame_matches both need it); card scenes use the bhakti sunburst. "#ad" stays on screen all along.
import React from 'react';
import { AbsoluteFill, Audio, Img, Series, interpolate, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';
import type { Episode, Line } from './types';
import { FONT, themeFor, type Theme } from './theme';
import { Scene } from './scenes';
import { Captions } from './Captions';

const clamp = { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' } as const;
const fallback = (text: string, fps: number) => Math.ceil((Math.max(1.6, text.split(/\s+/).length * 0.36 + 0.35) + 0.18) * fps);
export const DISCLOSURE_BOX = { left: 850, top: 34, width: 200, height: 80 };   // mirrored in scripts/remotion_render.py

const isPhoto = (l: Line) => l.visual.type === 'photo' || (l.visual.type === 'outro' && !!l.visual.photo);

const Rays: React.FC<{ t: Theme }> = ({ t }) => {
  const frame = useCurrentFrame();
  return (
    <AbsoluteFill style={{ background: `radial-gradient(circle at 50% 42%, ${t.bgB} 0%, ${t.bgA} 70%)`, overflow: 'hidden' }}>
      <div style={{ position: 'absolute', left: '50%', top: '42%', width: 3200, height: 3200, marginLeft: -1600, marginTop: -1600,
        background: `repeating-conic-gradient(${t.bgA} 0deg 10deg, ${t.bgB} 10deg 20deg)`, transform: `rotate(${frame * 0.12}deg)`, opacity: 0.85 }} />
      <AbsoluteFill style={{ background: 'radial-gradient(circle at 50% 42%, rgba(255,255,255,.30) 0%, transparent 45%)' }} />
    </AbsoluteFill>
  );
};

// The whole product photo on a cream card (product.png is already the card: photo contained, never cropped, no blur
// bars). Frame 0 shows it untouched, so video_render.first_frame_matches can compare it with the card image.
const PhotoLayer: React.FC<{ ep: Episode; t: Theme; duration: number; first: boolean }> = ({ ep, t, duration, first }) => {
  const frame = useCurrentFrame();
  const [x0, y0, x1, y1] = ep.box || [60, 400, 1020, 1400];
  const z = first ? interpolate(frame, [0, duration], [1, 1.05], clamp) : interpolate(frame, [0, duration], [1.04, 1], clamp);
  return (
    <AbsoluteFill>
      <Rays t={t} />
      {ep.product ? (
        <div style={{ position: 'absolute', left: x0, top: y0, width: x1 - x0, height: y1 - y0, overflow: 'hidden', borderRadius: 0,
          outline: `9px solid ${t.outline}`, boxShadow: `16px 16px 0 9px ${t.shadow}` }}>
          <Img src={staticFile(ep.product)} style={{ width: '100%', height: '100%', objectFit: 'fill', transform: `scale(${z})` }} />
        </div>
      ) : null}
      {ep.similar ? (
        <div style={{ position: 'absolute', left: 0, right: 0, top: y1 + 26, textAlign: 'center' }}>
          <span style={{ display: 'inline-block', padding: '8px 26px', borderRadius: 999, background: 'rgba(59,13,12,.88)', color: '#fde68a',
            fontFamily: FONT, fontWeight: 800, fontSize: 40 }}>{ep.similar}</span>
        </div>
      ) : null}
    </AbsoluteFill>
  );
};

const OutroCard: React.FC<{ line: Line; t: Theme }> = ({ line, t }) => {
  if (line.visual.type !== 'outro') return null;
  const v = line.visual;
  return <Scene visual={{ type: 'photo', headline: v.sub ? `${v.headline} · ${v.sub}` : v.headline }} t={t} duration={60} index={1} />;
};

export const Product: React.FC<Episode> = (ep) => {
  const { fps } = useVideoConfig();
  const t = themeFor(ep.style?.palette || 'bhakti', ep.n || 0);
  const durs = ep.lines.map((l) => l.durationInFrames ?? fallback(l.text, fps));
  return (
    <AbsoluteFill style={{ fontFamily: FONT, background: '#140806' }}>
      {ep.voice ? <Audio src={staticFile(ep.voice)} /> : null}
      {ep.music ? <Audio src={staticFile(ep.music)} volume={0.1} loop /> : null}
      <Series>
        {ep.lines.map((line, i) => (
          <Series.Sequence key={i} durationInFrames={durs[i]}>
            {isPhoto(line) ? <PhotoLayer ep={ep} t={t} duration={durs[i]} first={i === 0} /> : <Rays t={t} />}
            {line.visual.type === 'outro' && line.visual.photo ? <OutroCard line={line} t={t} /> : <Scene visual={line.visual} t={t} duration={durs[i]} index={i} product={ep.product} similar={ep.similar} />}
            {line.audio ? <Audio src={staticFile(line.audio)} /> : null}
            <Captions text={line.text} t={t} duration={durs[i]} />
          </Series.Sequence>
        ))}
      </Series>
      {ep.disclosure ? (
        <div style={{ position: 'absolute', ...DISCLOSURE_BOX, borderRadius: 20, background: 'rgba(20,8,6,.82)', color: '#ffffff',
          display: 'grid', placeItems: 'center', fontFamily: FONT, fontWeight: 900, fontSize: 46, border: '3px solid rgba(255,255,255,.7)' }}>
          {ep.disclosure}
        </div>
      ) : null}
    </AbsoluteFill>
  );
};
