export type Visual =
  | { type: 'photo'; headline?: string }                 // the product photo in the product area (frame 0 shows it)
  | { type: 'title'; headline: string; emoji?: string }
  | { type: 'box'; label: string; sub?: string; emoji?: string; photo?: boolean }   // photo: the product photo instead of an icon
  | { type: 'stat'; value: string; label: string }
  | { type: 'counter'; from: number; to: number; unit?: string; label?: string; decimals?: number }
  | { type: 'compare'; left: { label: string; value: string }; right: { label: string; value: string } }
  | { type: 'list'; items: string[] }
  | { type: 'outro'; headline: string; sub?: string; photo?: boolean };

export type Line = { text: string; chapter?: string; visual: Visual; audio?: string | null; durationInFrames?: number };

export type Episode = {
  id: string; n: number; title: string; fps: number; width: number; height: number;
  style: { world: string; palette: string; structure: string };
  music?: string | null;
  voice?: string | null;          // one voice track for the whole Short (line durations follow its timings)
  bg?: string | null;             // blurred full-frame product background (public/ path)
  product?: string | null;        // product photo fitted to the product area (public/ path)
  box?: [number, number, number, number];   // photo card x0, y0, x1, y1 (the whole photo; nothing is drawn over it)
  similar?: string | null;        // "मिलता-जुलता उत्पाद" label whenever the photo is a similar item
  disclosure?: string;            // "#ad", on screen for the whole Short
  lines: Line[];
};
