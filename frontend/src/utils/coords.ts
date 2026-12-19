import type { Vec3 } from '../types/twin';

/**
 * Converts a 3D point or vector from Backend API coordinates (right-handed Z-up, meters)
 * to Three.js / Rapier.js coordinates (right-handed Y-up, meters).
 *
 * Transformation: (x, y, z) -> (x, z, -y)
 * Rotation matrix has det = +1, preserving right-handedness and lengths.
 */
export function backendToThree(v: Vec3): Vec3 {
  const [x, y, z] = v;
  return [x, z, y === 0 ? 0 : -y];
}

/**
 * Converts a 3D surface normal or unit direction vector from Backend Z-up
 * to Three.js Y-up. Because the coordinate mapping is a pure proper rotation,
 * normals transform identically to positions and preserve unit length.
 */
export function backendNormalToThree(n: Vec3): Vec3 {
  const [nx, ny, nz] = n;
  return [nx, nz, ny === 0 ? 0 : -ny];
}

/**
 * Inverse transform from Three.js Y-up back to Backend Z-up.
 */
export function threeToBackend(v: Vec3): Vec3 {
  const [x, y, z] = v;
  return [x, z === 0 ? 0 : -z, y];
}
