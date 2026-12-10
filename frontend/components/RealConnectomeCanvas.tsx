"use client";

import { useEffect, useRef } from "react";

import { BrainActivity, BrainAtlas, BrainPhase } from "@/lib/types";

/**
 * The real brain: 10,000 FlyWire v783 neurons at their actual positions
 * (front view), lit by the spikes the backend simulation produced.
 *
 * Nothing here is invented. While the backend is computing there is no data
 * yet, so the brain is shown dim and still. When the answer arrives, the
 * 150 ms of simulated activity is replayed REPLAY_SLOWDOWN times slower:
 * a neuron flashes at its first spike, stays lit until its last spike
 * (brighter for more spikes), then keeps a faint afterglow so the final frame
 * shows everything that fired. Stimulated input neurons are green; the
 * descending neurons that voted for the chosen column glow red at the end.
 */

const REPLAY_SLOWDOWN = 16;
const FLASH_MS = 6; // simulated ms a first spike stays extra bright
const TRAIL_MS = 4; // simulated ms a neuron stays lit after its last spike

// Region colours match the panel legend (globals.css tokens).
const RGB: [number, number, number][] = [
  [56, 189, 248], // 0 optic lobe
  [246, 166, 35], // 1 central brain
  [148, 163, 184], // 2 other (non-visual sensory, ascending, endocrine)
  [251, 59, 83], // 3 descending / motor
  [74, 222, 128], // 4 stimulated by the board
  [255, 92, 110], // 5 readout group of the chosen column
];
const CLASSES = RGB.length;
const BUCKETS = 8;

interface Props {
  atlas: BrainAtlas;
  activity: BrainActivity | null;
  phase: BrainPhase;
  flyColumn: number | null;
}

export default function RealConnectomeCanvas({ atlas, activity, phase, flyColumn }: Props) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const live = useRef({ activity, phase, flyColumn, replayStart: 0 });

  useEffect(() => {
    live.current.phase = phase;
  }, [phase]);

  useEffect(() => {
    live.current.flyColumn = flyColumn;
  }, [flyColumn]);

  useEffect(() => {
    // New decision: restart the replay from t = 0.
    live.current.activity = activity;
    live.current.replayStart = performance.now();
  }, [activity]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d", { alpha: false });
    if (!ctx) return;

    const n = atlas.x.length;
    const count = new Float32Array(n);
    const first = new Float32Array(n);
    const last = new Float32Array(n);
    const driven = new Uint8Array(n);
    let shown: BrainActivity | null = null;

    const ingest = (a: BrainActivity | null) => {
      count.fill(0);
      driven.fill(0);
      shown = a;
      if (!a || a.atlas !== atlas.id) return; // mismatched atlas: show nothing rather than wrong neurons
      a.neurons.forEach((i, k) => {
        count[i] = a.spike_counts[k];
        first[i] = a.first_spike_ms[k];
        last[i] = a.last_spike_ms[k];
      });
      for (const i of a.driven) driven[i] = 1;
    };

    const batches: number[][] = Array.from({ length: CLASSES * BUCKETS }, () => []);
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    let width = 0;
    let height = 0;
    const resize = () => {
      const rect = canvas.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = Math.max(rect.width, 1);
      height = Math.max(rect.height, 1);
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(canvas);

    let raf = 0;
    let dim = 0; // 0..1, fades the previous decision out while a new one is computing
    let lastFrame = performance.now();

    const draw = (now: number) => {
      const dt = Math.min(now - lastFrame, 64);
      lastFrame = now;
      const state = live.current;
      if (state.activity !== shown) ingest(state.activity);

      const thinking = state.phase === "thinking";
      dim = thinking ? Math.min(1, dim + dt / 300) : Math.max(0, dim - dt / 200);

      const simTotal = shown?.sim_time_ms ?? 150;
      const elapsed = (now - state.replayStart) / REPLAY_SLOWDOWN;
      const simT = !shown ? -1 : reduceMotion ? simTotal : Math.min(simTotal, elapsed);
      const done = !!shown && simT >= simTotal;

      // Fit the front view, preserving the real aspect ratio.
      const boxW = Math.min(width * 0.94, height * 0.86 * atlas.aspect);
      const scale = boxW / 1000;
      const offX = (width - boxW) / 2;
      const offY = (height - boxW / atlas.aspect) / 2;

      ctx.fillStyle = "#04060b";
      ctx.fillRect(0, 0, width, height);

      for (const b of batches) b.length = 0;
      const lit = 1 - dim;
      for (let i = 0; i < n; i += 1) {
        let cls = atlas.region[i];
        let v = 0.14; // resting: every neuron faintly visible at its real position
        if (shown && simT >= 0) {
          if (driven[i]) {
            cls = 4;
            v = 0.14 + lit * 0.55;
          }
          const c = count[i];
          if (c > 0 && simT >= first[i]) {
            const strength = Math.min(1, Math.log1p(c) / Math.log1p(40));
            if (simT - first[i] < FLASH_MS && !done) v = 1.15;
            else if (simT <= last[i] + TRAIL_MS && !done) v = Math.max(v, 0.45 + 0.5 * strength);
            else v = Math.max(v, 0.22 + 0.33 * strength); // afterglow
            v = 0.14 + (v - 0.14) * lit;
          }
          if (done && state.flyColumn !== null && atlas.readout[i] === state.flyColumn) {
            cls = 5;
            v = 0.14 + lit * 1.0;
          }
        }
        const bucket = Math.min(BUCKETS - 1, Math.floor((v / 1.2) * BUCKETS));
        batches[cls * BUCKETS + bucket].push(i);
      }

      ctx.globalCompositeOperation = "lighter";
      for (let cls = 0; cls < CLASSES; cls += 1) {
        const [r, g, b] = RGB[cls];
        for (let k = 0; k < BUCKETS; k += 1) {
          const idx = batches[cls * BUCKETS + k];
          if (!idx.length) continue;
          const level = (k + 0.5) / BUCKETS;
          ctx.fillStyle = `rgba(${r},${g},${b},${Math.min(0.92, 0.12 + level * 0.8).toFixed(3)})`;
          const size = level > 0.5 ? 2.2 : 1.4;
          for (const i of idx) {
            ctx.fillRect(offX + atlas.x[i] * scale, offY + atlas.y[i] * scale, size, size);
          }
          if (level > 0.7) {
            ctx.fillStyle = `rgba(${r},${g},${b},0.07)`;
            for (const i of idx) {
              ctx.fillRect(offX + atlas.x[i] * scale - 2.5, offY + atlas.y[i] * scale - 2.5, 7, 7);
            }
          }
        }
      }
      ctx.globalCompositeOperation = "source-over";

      // Simulated-time clock: the replay is a slowed-down view of real data.
      if (shown && !thinking) {
        ctx.font = "10px ui-monospace, SFMono-Regular, Menlo, monospace";
        ctx.fillStyle = "rgba(148,163,184,0.85)";
        const text = done
          ? `${simTotal.toFixed(0)} ms simulated · ${shown.neurons.length.toLocaleString()} of the ${n.toLocaleString()} shown fired (view favours active neurons)`
          : `t = ${simT.toFixed(1)} ms · replay ${REPLAY_SLOWDOWN}× slower`;
        ctx.fillText(text, 14, height - 12);
      }

      raf = requestAnimationFrame(draw);
    };

    raf = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(raf);
      observer.disconnect();
    };
  }, [atlas]);

  return <canvas ref={canvasRef} aria-hidden className="block h-full w-full" />;
}
