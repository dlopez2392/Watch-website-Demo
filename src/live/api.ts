import type { WatchSpec } from '../lib/watches';

/** three: the whole watch; dial: straight on, close; side: the flank and crown; strap: the strap laid out; back: turned over */
export type View = 'three' | 'dial' | 'side' | 'strap' | 'back';
export interface ViewerEvents {
  /** a watch is on the stone and drawn */
  onReady?(): void;
  /** the path tracer's progress, 0..1; 1 when the picture is finished; null when it has been left */
  onPhotograph?(p: number | null): void;
  onLost?(): void;
}
/** The live watch. One canvas, one watch at a time, on a slab of stone, lit by the page's sun. */
export interface Viewer {
  show(spec: WatchSpec): Promise<void>;
  look(view: View): void;
  turn(dx: number, dy: number): void;
  zoom(k: number): void;
  /** leave space for the panel: the share of the frame's width (0..1) and height covered on the right and at the bottom */
  inset(right: number, bottom: number): void;
  /** hold still and let the path tracer finish the picture */
  photograph(): void;
  release(): void;
  save(): Promise<Blob>;
  run(on: boolean): void;
  dispose(): void;
}
