import RAPIER from '@dimforge/rapier3d-compat';
import type { Vec3 } from '../types/twin';
import { backendToThree } from './coords';

export const STEP_S = 1 / 120;
export const RAMP_HALF_LEN = 0.22; // 44 cm ramp length
export const RAMP_HALF_THICK = 0.006;
export const RAMP_HALF_WIDTH = 0.085;
export const START_ALONG_RAMP = -0.12; // start 12 cm up-slope from pivot

export function tiltQuaternion(tiltDeg: number): { x: number; y: number; z: number; w: number } {
  const rad = (-tiltDeg * Math.PI) / 180;
  return {
    x: 0,
    y: 0,
    z: Math.sin(rad / 2),
    w: Math.cos(rad / 2),
  };
}

export function objectStartTransform(tiltDeg: number, halfHeight: number) {
  const rad = (tiltDeg * Math.PI) / 180;
  const normalOffset = RAMP_HALF_THICK + halfHeight + 0.0005;
  const x = START_ALONG_RAMP * Math.cos(rad) + normalOffset * Math.sin(rad);
  const y = -START_ALONG_RAMP * Math.sin(rad) + normalOffset * Math.cos(rad);
  return { x, y, z: 0, q: tiltQuaternion(tiltDeg) };
}

// Resolve displacement in the current ramp frame, even after sliding starts.
export function downRamp(position: { x: number; y: number }, tiltDeg: number): number {
  const rad = tiltDeg * Math.PI / 180;
  return position.x * Math.cos(rad) - position.y * Math.sin(rad) - START_ALONG_RAMP;
}

export function createIncline(
  world: RAPIER.World,
  tiltDeg: number,
  muS: number,
  massKg: number,
  com: Vec3,
  [boxHalfX, boxHalfY, boxHalfZ]: Vec3,
) {
  if (![boxHalfX, boxHalfY, boxHalfZ].every((v) => Number.isFinite(v) && v > 0) ||
      !Number.isFinite(muS) || muS < 0 || !Number.isFinite(tiltDeg) || tiltDeg < 0 || tiltDeg > 40) {
    throw new Error('Invalid box dimensions, friction or incline angle.');
  }
  world.timestep = STEP_S;
  const initPose = objectStartTransform(tiltDeg, boxHalfY);

  const rampBody = world.createRigidBody(
    RAPIER.RigidBodyDesc.kinematicPositionBased()
      .setTranslation(0, 0, 0)
      .setRotation(initPose.q)
  );
  const rampCollider = world.createCollider(
    RAPIER.ColliderDesc.cuboid(RAMP_HALF_LEN, RAMP_HALF_THICK, RAMP_HALF_WIDTH)
      .setFriction(muS)
      .setFrictionCombineRule(RAPIER.CoefficientCombineRule.Min)
      .setRestitution(0.0),
    rampBody
  );

  // The cuboid is centered at half height, while the API measures CoM from its base.
  const [comOffsetX, height, comOffsetZ] = backendToThree(com);
  const comOffsetY = height - boxHalfY;
  if (!Number.isFinite(massKg) || massKg <= 0 ||
      ![comOffsetX, comOffsetY, comOffsetZ].every(Number.isFinite) ||
      Math.abs(comOffsetX) > boxHalfX || Math.abs(comOffsetY) > boxHalfY ||
      Math.abs(comOffsetZ) > boxHalfZ) {
    throw new Error('Mass or center of mass is inconsistent with the simulation box.');
  }
  const lx = boxHalfX * 2;
  const ly = boxHalfY * 2;
  const lz = boxHalfZ * 2;
  const ix = Math.max(1e-6, (massKg / 12) * (ly * ly + lz * lz));
  const iy = Math.max(1e-6, (massKg / 12) * (lx * lx + lz * lz));
  const iz = Math.max(1e-6, (massKg / 12) * (lx * lx + ly * ly));

  const objBody = world.createRigidBody(
    RAPIER.RigidBodyDesc.dynamic()
      .setTranslation(initPose.x, initPose.y, initPose.z)
      .setRotation(initPose.q)
      .setLinearDamping(0.02)
      .setAngularDamping(0.25)
  );
  const objCollider = world.createCollider(
    RAPIER.ColliderDesc.cuboid(boxHalfX, boxHalfY, boxHalfZ)
      .setDensity(0.0)
      .setFriction(muS)
      .setFrictionCombineRule(RAPIER.CoefficientCombineRule.Min)
      .setRestitution(0.0),
    objBody
  );
  objBody.setAdditionalMassProperties(
    massKg,
    { x: comOffsetX, y: comOffsetY, z: comOffsetZ },
    { x: ix, y: iy, z: iz },
    { x: 0, y: 0, z: 0, w: 1 },
    true
  );
  return {
    rampBody, rampCollider, objBody, objCollider, initPose, comOffsetX, comOffsetY, comOffsetZ,
  };
}
