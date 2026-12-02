import React from 'react';
import { Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';
import type { Visual } from './types';
import { FONT, type Theme } from './theme';

const pop = (frame: number, fps: number, delay = 0) => spring({ frame: frame - delay, fps, config: { damping: 12, stiffness: 170, mass: 0.7 } });

// Text that shrinks to fit its box instead of clipping. Devanagari vowel signs and halants take no width of their
// own, so they are not counted; long labels may wrap onto `lines` lines.
const visLen = (text: string) => text.replace(/[\u0900-\u0903\u093A-\u094F\u0951-\u0957\u0962\u0963\u200c\u200d]/g, '').length;
const fit = (text: string, max: number, room: number, lines = 1) =>
  Math.round(Math.min(max, (room * lines) / Math.max(1, visLen(text) * 0.62)));
const rows = (text: string, perLine: number) => (visLen(text) > perLine ? 2 : 1);

const Box: React.FC<React.PropsWithChildren<{ t: Theme; scale?: number; tilt?: number; fill?: string; ink?: string; style?: React.CSSProperties }>> = ({ t, scale = 1, tilt = 0, fill, ink, style, children }) => (
  <div style={{ background: fill || t.box, color: ink || t.ink, border: `9px solid ${t.outline}`, borderRadius: 44, padding: '44px 52px',
    boxShadow: t.glow ? `0 0 46px ${t.outline}, inset 0 0 30px rgba(255,255,255,.06)` : `14px 14px 0 ${t.shadow}`,
    transform: `scale(${scale}) rotate(${tilt}deg)`, textAlign: 'center', fontFamily: FONT, fontWeight: 900, ...style }}>
    {children}
  </div>
);

export const Scene: React.FC<{ visual: Visual; t: Theme; duration: number; index: number; product?: string | null; similar?: string | null }> = ({ visual: v, t, duration, index, product, similar }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = pop(frame, fps);
  const out = interpolate(frame, [duration - 5, duration], [1, 0.94], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const tilt = (index % 2 ? 1 : -1) * 1.6;
  const wrap: React.CSSProperties = { position: 'absolute', left: 80, right: 80, top: 250, height: 1150, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 44, transform: `scale(${out})` };
  const onAccent = t.glow ? '#06102e' : '#ffffff';

  switch (v.type) {
    case 'photo':
      return v.headline ? (
        <div style={{ position: 'absolute', left: 50, right: 50, top: 120, height: 260, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          <Box t={t} scale={pop(frame, fps, 3)} tilt={tilt * 0.6} fill={t.accent} ink={onAccent} style={{ fontSize: fit(v.headline, 84, 860, rows(v.headline, 16)), lineHeight: 1.22, padding: '24px 40px', maxWidth: 960, borderRadius: 36 }}>{v.headline}</Box>
        </div>
      ) : null;
    case 'title':
      return (
        <div style={wrap}>
          {v.emoji ? <div style={{ fontSize: 230, transform: `scale(${s}) rotate(${interpolate(s, [0, 1], [-25, 0])}deg)` }}>{v.emoji}</div> : null}
          <Box t={t} scale={s} tilt={tilt} fill={t.accent} ink={onAccent} style={{ fontSize: fit(v.headline, 170, 800, rows(v.headline, 10)), lineHeight: 1.15, padding: '40px 60px', maxWidth: 920 }}>{v.headline}</Box>
        </div>
      );
    case 'box':
      return (
        <div style={wrap}>
          <Box t={t} scale={s} tilt={tilt} style={{ width: 760 }}>
            {v.photo && product ? (
              <div>
                <Img src={staticFile(product)} style={{ width: 560, height: 584, objectFit: 'contain', borderRadius: 18, display: 'block', margin: '0 auto' }} />
                {similar ? <div style={{ fontSize: 30, marginTop: 6, opacity: 0.75 }}>{similar}</div> : null}
              </div>
            ) : v.emoji ? <div style={{ fontSize: 190, lineHeight: 1.1 }}>{v.emoji}</div> : null}
            <div style={{ fontSize: fit(v.label, 104, 640, rows(v.label, 12)), marginTop: 16, lineHeight: 1.2 }}>{v.label}</div>
          </Box>
          {v.sub ? <Box t={t} scale={pop(frame, fps, 7)} tilt={-tilt} fill={t.accent2} ink={onAccent} style={{ fontSize: fit(v.sub, 62, 720), padding: '22px 40px', borderRadius: 30 }}>{v.sub}</Box> : null}
        </div>
      );
    case 'stat':
      return (
        <div style={wrap}>
          <Box t={t} scale={s} tilt={tilt} style={{ minWidth: 560, maxWidth: 920 }}>
            <div style={{ fontSize: fit(v.value, 300, 760), lineHeight: 1, color: t.accent }}>{v.value}</div>
          </Box>
          <Box t={t} scale={pop(frame, fps, 6)} fill={t.accent2} ink={onAccent} style={{ fontSize: fit(v.label, 64, 760), padding: '22px 40px', borderRadius: 30 }}>{v.label}</Box>
        </div>
      );
    case 'counter': {
      const p = interpolate(frame, [6, Math.max(12, Math.min(duration - 12, 40))], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
      const value = (v.from + (v.to - v.from) * p).toFixed(v.decimals ?? 0);
      return (
        <div style={wrap}>
          <Box t={t} scale={s} tilt={tilt} style={{ width: 820 }}>
            <div style={{ fontSize: 250, lineHeight: 1, color: t.accent, fontVariantNumeric: 'tabular-nums' }}>{value}</div>
            {v.unit ? <div style={{ fontSize: 88, marginTop: 8 }}>{v.unit}</div> : null}
            <div style={{ height: 30, borderRadius: 15, border: `6px solid ${t.outline}`, marginTop: 34, overflow: 'hidden', background: t.glow ? 'rgba(255,255,255,.08)' : '#eef0f6' }}>
              <div style={{ width: `${p * 100}%`, height: '100%', background: t.accent2 }} />
            </div>
          </Box>
          {v.label ? <Box t={t} scale={pop(frame, fps, 6)} fill={t.accent2} ink={onAccent} style={{ fontSize: fit(v.label, 60, 720), padding: '20px 38px', borderRadius: 30 }}>{v.label}</Box> : null}
        </div>
      );
    }
    case 'compare':
      return (
        <div style={{ ...wrap, flexDirection: 'row', gap: 36 }}>
          {[v.left, v.right].map((side, i) => (
            <Box key={i} t={t} scale={pop(frame, fps, i * 8)} tilt={i ? 2 : -2} fill={i ? t.accent2 : t.box} ink={i ? onAccent : t.ink} style={{ flex: 1, padding: '48px 24px', minHeight: 420, display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 22 }}>
              <div style={{ fontSize: fit(side.label, 58, 400), opacity: 0.85 }}>{side.label}</div>
              <div style={{ fontSize: Math.max(84, fit(side.value, 130, 380)), lineHeight: 1.04 }}>{side.value}</div>
            </Box>
          ))}
        </div>
      );
    case 'list':
      return (
        <div style={{ ...wrap, gap: 30 }}>
          {v.items.slice(0, 4).map((item, i) => (
            <Box key={i} t={t} scale={pop(frame, fps, i * Math.max(5, Math.floor((duration - 20) / 5)))} tilt={i % 2 ? 1 : -1} fill={i === v.items.length - 1 ? t.accent : t.box} ink={i === v.items.length - 1 ? onAccent : t.ink}
              style={{ width: 800, fontSize: fit(item, 70, 640, rows(item, 16)), lineHeight: 1.2, padding: '28px 36px', borderRadius: 32, textAlign: 'left', display: 'flex', alignItems: 'center', gap: 26 }}>
              <span style={{ flex: 'none', width: 78, height: 78, borderRadius: 20, border: `6px solid ${t.outline}`, background: t.accent2, color: onAccent, display: 'grid', placeItems: 'center', fontSize: 46 }}>{i + 1}</span>
              <span>{item}</span>
            </Box>
          ))}
        </div>
      );
    case 'outro':
    default: {
      const o = v as Extract<Visual, { type: 'outro' }>;
      return (
        <div style={wrap}>
          <Box t={t} scale={s} tilt={tilt} fill={t.accent} ink={onAccent} style={{ fontSize: fit(o.headline || '', 110, 1500), lineHeight: 1.06, maxWidth: 900 }}>{o.headline}</Box>
          {o.sub ? <Box t={t} scale={pop(frame, fps, 8)} style={{ fontSize: 60, padding: '22px 44px', borderRadius: 999 }}>{o.sub}</Box> : null}
        </div>
      );
    }
  }
};
