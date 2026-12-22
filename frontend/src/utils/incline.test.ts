import RAPIER from '@dimforge/rapier3d-compat';
import { beforeAll, describe, expect, it } from 'vitest';
import { createIncline, downRamp, objectStartTransform } from './incline';

describe('Rapier incline', () => {
  beforeAll(async () => { await RAPIER.init(); });

  it('retains the measured mass and off-center 3D CoM in WASM', () => {
    const world = new RAPIER.World({ x: 0, y: -9.80665, z: 0 });
    try {
      const { objBody } = createIncline(world, 0, 0.28, 0.245, [0.012, 0.008, 0.039], [0.03, 0.03, 0.03]);
      world.step();
      expect(objBody.mass()).toBeCloseTo(0.245, 6);
      expect(objBody.localCom().x).toBeCloseTo(0.012, 6);
      expect(objBody.localCom().y).toBeCloseTo(0.009, 6);
      expect(objBody.localCom().z).toBeCloseTo(-0.008, 6);
      expect(() => createIncline(world, 0, 0.28, 0.245, [0.12, 0, 0], [0.03, 0.03, 0.03])).toThrow();
    } finally {
      world.free();
    }
  });

  it('distinguishes a stationary body and a slide under the same gravity and friction', () => {
    function distanceAfterQuarterSecond(tilt: number) {
      const world = new RAPIER.World({ x: 0, y: -9.80665, z: 0 });
      try {
        const { objBody } = createIncline(world, tilt, 0.28, 0.245, [0, 0, 0.03], [0.03, 0.03, 0.03]);
        for (let i = 0; i < 30; i++) world.step();
        return downRamp(objBody.translation(), tilt);
      } finally {
        world.free();
      }
    }
    expect(Math.abs(distanceAfterQuarterSecond(5))).toBeLessThan(0.001);
    const displacement = distanceAfterQuarterSecond(30);
    const theory = 0.5 * 9.80665 * (0.5 - 0.28 * Math.cos(Math.PI / 6)) * 0.25 ** 2;
    expect(Math.abs(displacement - theory)).toBeLessThan(0.005);
  });

  it('measures displacement from the rotating reference, not a frozen world position', () => {
    for (const degrees of [0, 12, 30, 40]) {
      const { x, y } = objectStartTransform(degrees, 0.03);
      const radians = degrees * Math.PI / 180;
      expect(downRamp({ x, y }, degrees)).toBeCloseTo(0, 10);
      expect(downRamp({
        x: x + 0.05 * Math.cos(radians),
        y: y - 0.05 * Math.sin(radians),
      }, degrees)).toBeCloseTo(0.05, 10);
    }
  });
});
