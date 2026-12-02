// "Box world": everything on screen is a chunky rounded box with a thick outline
// and a hard offset shadow. The palette decides the mood; the episode number picks the hue.
export type Theme = {
  name: string; bgA: string; bgB: string; rays: boolean; grid: boolean; glow: boolean;
  box: string; ink: string; outline: string; shadow: string; accent: string; accent2: string;
  caption: string; captionHi: string; captionStroke: string;
};

const SUN: [string, string, string, string][] = [
  ['#ff8a1f', '#ffb13d', '#ff2d7a', '#12c8d6'],   // orange
  ['#16b8e8', '#57d4f5', '#ffcf1a', '#ff3d6e'],   // cyan
  ['#f43fa0', '#ff78c0', '#ffe14d', '#25c7b0'],   // pink
  ['#27c26a', '#63dd90', '#ffd43b', '#3b6cff'],   // green
  ['#6a4cff', '#9a84ff', '#ffd43b', '#ff5a8a'],   // violet
];

// Bhakti: saffron, marigold, maroon and temple gold (Going Social / Formless audience).
const BHAKTI: [string, string, string, string][] = [
  ['#c2410c', '#f59e0b', '#9f1239', '#7c2d12'],   // saffron
  ['#b45309', '#fbbf24', '#be123c', '#6b21a8'],   // marigold
  ['#881337', '#e11d48', '#f59e0b', '#7c2d12'],   // maroon rose
  ['#a16207', '#facc15', '#c2410c', '#831843'],   // temple gold
];

export function themeFor(palette: string, n: number): Theme {
  if (palette === 'bhakti') {
    const [bgA, bgB, accent, accent2] = BHAKTI[n % BHAKTI.length];
    return { name: 'bhakti', bgA, bgB, rays: true, grid: false, glow: false,
      box: '#fff8e7', ink: '#3b0d0c', outline: '#3b0d0c', shadow: '#3b0d0c', accent, accent2,
      caption: '#ffffff', captionHi: '#fde047', captionStroke: '#3b0d0c' };
  }
  if (palette === 'neon') {
    const [accent, accent2] = [['#3df5ff', '#ff4fd8'], ['#7dff6b', '#3df5ff'], ['#ffd23d', '#ff4fd8']][n % 3];
    return { name: 'neon', bgA: '#070b2a', bgB: '#12175a', rays: false, grid: true, glow: true,
      box: '#101645', ink: '#ffffff', outline: accent, shadow: 'rgba(0,0,0,.55)', accent, accent2,
      caption: '#ffffff', captionHi: accent, captionStroke: '#050824' };
  }
  if (palette === 'paper') {
    return { name: 'paper', bgA: '#e6f4ee', bgB: '#d3ebe2', rays: false, grid: true, glow: false,
      box: '#ffffff', ink: '#14213d', outline: '#14213d', shadow: '#14213d', accent: '#ff5a36', accent2: '#2f6bff',
      caption: '#ffffff', captionHi: '#ffd43b', captionStroke: '#14213d' };
  }
  const [bgA, bgB, accent, accent2] = SUN[n % SUN.length];
  return { name: 'sunburst', bgA, bgB, rays: true, grid: false, glow: false,
    box: '#ffffff', ink: '#1b1b3a', outline: '#1b1b3a', shadow: '#1b1b3a', accent, accent2,
    caption: '#ffffff', captionHi: '#ffe14d', captionStroke: '#1b1b3a' };
}

// Devanagari first: Noto Sans Devanagari (cloud, fonts-noto-core) or Kohinoor Devanagari (Mac); emoji from the system.
export const FONT = '"Noto Sans Devanagari","Kohinoor Devanagari","Arial Black","Segoe UI Black","Helvetica Neue",Arial,"Noto Color Emoji","Apple Color Emoji",sans-serif';
