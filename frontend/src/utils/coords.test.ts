import { describe, expect, it } from 'vitest';
import { backendNormalToThree, backendToThree, threeToBackend } from './coords';

describe('coords Z-up <-> Y-up transforms', () => {
  it('maps backend Z-up basis vectors to Three.js Y-up right-handed basis', () => {
    expect(backendToThree([1, 0, 0])).toEqual([1, 0, 0]);
    expect(backendToThree([0, 1, 0])).toEqual([0, 0, -1]);
    expect(backendToThree([0, 0, 1])).toEqual([0, 1, 0]);
  });

  it('preserves Euclidean norm and round-trips cleanly', () => {
    const p: [number, number, number] = [0.012, 0.008, 0.039];
    const t = backendToThree(p);
    expect(t).toEqual([0.012, 0.039, -0.008]);

    const normOrig = Math.hypot(...p);
    const normThree = Math.hypot(...t);
    expect(normThree).toBeCloseTo(normOrig, 10);

    const back = threeToBackend(t);
    expect(back[0]).toBeCloseTo(p[0], 10);
    expect(back[1]).toBeCloseTo(p[1], 10);
    expect(back[2]).toBeCloseTo(p[2], 10);
  });

  it('maps normals identically to positions', () => {
    expect(backendNormalToThree([0, -1, 0])).toEqual([0, 0, 1]);
  });
});
