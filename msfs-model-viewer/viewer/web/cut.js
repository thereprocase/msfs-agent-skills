// Section cuts. The card only cuts the model away; the cut faces are worked out here from the triangles, part by
// part, so that a face is filled only where the part is a closed shell at the plane. An open shell gets its edge
// line and is named "open shell", never a fill.
import * as THREE from 'three';

export const CAP_OFFSET = 5e-5;     // metres: the faces lie this far inside the kept side, clear of the cutting plane
const WELD = 1e-5;                  // metres: two cut points nearer than this are one point

// The planes of a cut of the spec: {normal, point, flip, thickness}. Kept is where every plane is positive.
export function cutPlanes(cut) {
  if (!cut) return [];
  const n = new THREE.Vector3(...cut.normal).normalize().multiplyScalar(cut.flip ? -1 : 1), p = new THREE.Vector3(...cut.point);
  const planes = [new THREE.Plane(n.clone(), -n.dot(p))];
  if (cut.thickness > 0) planes.push(new THREE.Plane(n.clone().negate(), n.dot(p) + cut.thickness));
  return planes;
}

// Two axes in the plane, for drawings: u to the right and v up when one looks straight at the cut face
// (from the side that was cut away, along the normal).
export function planeAxes(normal) {
  const n = normal.clone().normalize();
  const up = Math.abs(n.y) > 0.9 ? new THREE.Vector3(0, 0, 1) : new THREE.Vector3(0, 1, 0);
  const u = new THREE.Vector3().crossVectors(n, up).normalize(), v = new THREE.Vector3().crossVectors(u, n).normalize();
  return { u, v };
}

function shownMesh(m) { for (let o = m; o; o = o.parent) if (!o.visible) return false; return true; }

// Clip the piece a-b to the inside of a box given as planes. Returns false when nothing is left.
function clipToPlanes(a, b, planes) {
  for (const plane of planes) {
    const da = plane.distanceToPoint(a), db = plane.distanceToPoint(b);
    if (da < 0 && db < 0) return false;
    if (da < 0) a.lerp(b, da / (da - db)); else if (db < 0) b.lerp(a, db / (db - da));
  }
  return true;
}

// Every triangle that the plane crosses gives one piece of line. Returns Map(part name -> [x1,y1,z1,x2,y2,z2,...]) in metres.
export function cutSegments(meshes, plane, nameOf) {
  const out = new Map(), inverse = new THREE.Matrix4(), local = new THREE.Plane(), a = new THREE.Vector3(), b = new THREE.Vector3(), p = new THREE.Vector3();
  let triangles = 0;
  for (const mesh of meshes) {
    if (!mesh.isMesh || !shownMesh(mesh) || mesh.userData.cap) continue;
    const geometry = mesh.geometry, position = geometry.attributes.position;
    if (!position) continue;
    mesh.updateWorldMatrix(true, false);
    const count = position.count, dist = new Float32Array(count);
    let point;      // (i, target) -> the place of vertex i in the frame in which dist was taken
    if (mesh.isSkinnedMesh) {
      mesh.skeleton.update();
      const world = new Float32Array(count * 3);
      for (let i = 0; i < count; i += 1) { mesh.getVertexPosition(i, p).applyMatrix4(mesh.matrixWorld); world[i * 3] = p.x; world[i * 3 + 1] = p.y; world[i * 3 + 2] = p.z; dist[i] = plane.distanceToPoint(p); }
      point = (i, t) => t.set(world[i * 3], world[i * 3 + 1], world[i * 3 + 2]);
    } else {
      local.copy(plane).applyMatrix4(inverse.copy(mesh.matrixWorld).invert());
      const nx = local.normal.x, ny = local.normal.y, nz = local.normal.z, c = local.constant;
      if (position.isInterleavedBufferAttribute || position.normalized) {
        for (let i = 0; i < count; i += 1) dist[i] = nx * position.getX(i) + ny * position.getY(i) + nz * position.getZ(i) + c;
        point = (i, t) => t.fromBufferAttribute(position, i).applyMatrix4(mesh.matrixWorld);
      } else {
        const array = position.array, size = position.itemSize;
        for (let i = 0, k = 0; i < count; i += 1, k += size) dist[i] = nx * array[k] + ny * array[k + 1] + nz * array[k + 2] + c;
        point = (i, t) => t.set(array[i * size], array[i * size + 1], array[i * size + 2]).applyMatrix4(mesh.matrixWorld);
      }
    }
    for (let i = 0; i < count; i += 1) if (dist[i] === 0) dist[i] = 1e-9;     // a vertex in the plane counts as kept
    const index = geometry.index ? geometry.index.array : null, n = index ? index.length / 3 : count / 3;
    const box = mesh.userData.clipBox || null;     // a neighbour is drawn inside the part's box only
    const va = new THREE.Vector3(), vb = new THREE.Vector3();
    // The crossing of an edge, always worked from its hidden end to its kept end: both triangles of an edge get the same point.
    const cross = (lo, hi, target) => { point(lo, a); point(hi, b); return target.copy(a).lerp(b, dist[lo] / (dist[lo] - dist[hi])); };
    for (let t = 0; t < n; t += 1) {
      const i0 = index ? index[t * 3] : t * 3, i1 = index ? index[t * 3 + 1] : t * 3 + 1, i2 = index ? index[t * 3 + 2] : t * 3 + 2;
      const s0 = dist[i0] > 0, s1 = dist[i1] > 0, s2 = dist[i2] > 0;
      if (s0 === s1 && s1 === s2) continue;
      triangles += 1;
      const ends = [];
      if (s0 !== s1) ends.push(s0 ? [i1, i0] : [i0, i1]);
      if (s1 !== s2) ends.push(s1 ? [i2, i1] : [i1, i2]);
      if (s2 !== s0) ends.push(s2 ? [i0, i2] : [i2, i0]);
      cross(ends[0][0], ends[0][1], va); cross(ends[1][0], ends[1][1], vb);
      if (box && !clipToPlanes(va, vb, box)) continue;
      const name = nameOf(mesh, t);
      if (name === null) continue;
      let list = out.get(name);
      if (!list) { list = []; out.set(name, list); }
      list.push(va.x, va.y, va.z, vb.x, vb.y, vb.z);
    }
  }
  return { parts: out, triangles };
}

// Join pieces of line to chains. points2: [u1,v1,u2,v2, ...] in metres in the plane. Returns {closed: [[u,v,...]], open: [[u,v,...]]}.
export function chain(points2) {
  const count = points2.length / 4, key = (u, v) => `${Math.round(u / WELD)},${Math.round(v / WELD)}`;
  const at = new Map(), ends = new Array(count * 2), used = new Uint8Array(count);
  for (let s = 0; s < count; s += 1) {
    const k0 = key(points2[s * 4], points2[s * 4 + 1]), k1 = key(points2[s * 4 + 2], points2[s * 4 + 3]);
    ends[s * 2] = k0; ends[s * 2 + 1] = k1;
    if (k0 === k1) { used[s] = 1; continue; }     // shorter than the weld: no line
    for (const k of [k0, k1]) { let list = at.get(k); if (!list) { list = []; at.set(k, list); } list.push(s); }
  }
  const next = (k, from) => { const list = at.get(k); if (list) for (const s of list) if (!used[s] && s !== from) return s; return -1; };
  const closed = [], open = [];
  for (let s0 = 0; s0 < count; s0 += 1) {
    if (used[s0]) continue;
    used[s0] = 1;
    const line = [points2[s0 * 4], points2[s0 * 4 + 1], points2[s0 * 4 + 2], points2[s0 * 4 + 3]];
    const startKey = ends[s0 * 2];
    let endKey = ends[s0 * 2 + 1], isClosed = false;
    for (;;) {      // forward
      if (endKey === startKey) { isClosed = true; break; }
      const s = next(endKey, -1);
      if (s < 0) break;
      used[s] = 1;
      const flip = ends[s * 2] !== endKey;
      line.push(points2[s * 4 + (flip ? 0 : 2)], points2[s * 4 + (flip ? 1 : 3)]);
      endKey = ends[s * 2 + (flip ? 0 : 1)];
    }
    if (!isClosed) {      // backward from the start, for an open chain
      let headKey = startKey;
      for (;;) {
        const s = next(headKey, -1);
        if (s < 0) break;
        used[s] = 1;
        const flip = ends[s * 2 + 1] !== headKey;
        line.unshift(points2[s * 4 + (flip ? 2 : 0)], points2[s * 4 + (flip ? 3 : 1)]);
        headKey = ends[s * 2 + (flip ? 1 : 0)];
        if (headKey === endKey) { isClosed = true; break; }
      }
    }
    if (isClosed) { line.length -= 2; if (line.length >= 6) closed.push(line); } else open.push(line);
  }
  return { closed, open };
}

export function loopArea(loop) {
  let sum = 0;
  for (let i = 0, n = loop.length / 2; i < n; i += 1) { const j = (i + 1) % n; sum += loop[i * 2] * loop[j * 2 + 1] - loop[j * 2] * loop[i * 2 + 1]; }
  return sum / 2;
}
function inside(u, v, loop) {
  let hit = false;
  for (let i = 0, n = loop.length / 2, j = n - 1; i < n; j = i, i += 1) {
    const ui = loop[i * 2], vi = loop[i * 2 + 1], uj = loop[j * 2], vj = loop[j * 2 + 1];
    if ((vi > v) !== (vj > v) && u < (uj - ui) * (v - vi) / (vj - vi) + ui) hit = !hit;
  }
  return hit;
}

function colourOf(name) {
  let h = 2166136261;
  for (let i = 0; i < name.length; i += 1) { h ^= name.charCodeAt(i); h = Math.imul(h, 16777619); }
  const hue = ((h >>> 0) * 137.508) % 360;
  return new THREE.Color().setHSL(hue / 360, 0.62, 0.52 + ((h >>> 9) % 3) * 0.07);
}

const outlineMaterial = new THREE.LineBasicMaterial({ color: 0x0b0e12 });
const openMaterial = new THREE.LineBasicMaterial({ color: 0xff7a00 });

// The filled faces and edge lines of one plane for one side. Returns {group, parts, segments, basis}.
export function buildCaps(meshes, plane, nameOf) {
  const { parts, triangles } = cutSegments(meshes, plane, nameOf);
  const { u, v } = planeAxes(plane.normal), origin = plane.normal.clone().multiplyScalar(-plane.constant);
  const lift = plane.normal.clone().multiplyScalar(CAP_OFFSET);
  const group = new THREE.Group();
  const world = (pu, pv, target) => target.copy(origin).addScaledVector(u, pu).addScaledVector(v, pv).add(lift);
  const report = [], outline = [], openLines = [], snap = [], faces = [], t = new THREE.Vector3();
  for (const [name, list] of parts) {
    const flat = new Array(list.length / 3 * 2);
    for (let i = 0, k = 0; i < list.length; i += 3, k += 2) { t.set(list[i], list[i + 1], list[i + 2]).sub(origin); flat[k] = t.dot(u); flat[k + 1] = t.dot(v); }
    const { closed, open } = chain(flat);
    const loops = closed.filter((loop) => Math.abs(loopArea(loop)) > 1e-10);
    // Even-odd: a loop inside an odd number of loops of the same part is a hole (the inner skin of a wall).
    const depth = loops.map((loop, i) => loops.reduce((d, other, j) => d + (j !== i && inside(loop[0], loop[1], other) ? 1 : 0), 0));
    const positions = [], colour = colourOf(name);
    let area = 0;
    loops.forEach((loop, i) => {
      if (depth[i] % 2) return;
      const holes = loops.filter((other, j) => depth[j] === depth[i] + 1 && inside(other[0], other[1], loop));
      const pts = (l) => { const r = []; for (let k = 0; k < l.length; k += 2) r.push(new THREE.Vector2(l[k], l[k + 1])); return r; };
      const contour = pts(loop), holePts = holes.map(pts), all = contour.concat(...holePts);
      area += Math.abs(loopArea(loop)) - holes.reduce((s, h) => s + Math.abs(loopArea(h)), 0);
      for (const tri of THREE.ShapeUtils.triangulateShape(contour, holePts)) for (const k of tri) { world(all[k].x, all[k].y, t); positions.push(t.x, t.y, t.z); }
    });
    const gross = loops.reduce((s, loop, i) => s + (depth[i] % 2 ? 0 : Math.abs(loopArea(loop))), 0);     // with the room inside a wall
    if (positions.length) faces.push({ name, area: gross, positions, colour });
    for (const loop of loops) for (let i = 0, n = loop.length / 2; i < n; i += 1) { const j = (i + 1) % n; world(loop[i * 2], loop[i * 2 + 1], t); outline.push(t.x, t.y, t.z); world(loop[j * 2], loop[j * 2 + 1], t); outline.push(t.x, t.y, t.z); }
    for (const line of open) for (let i = 0; i + 3 < line.length; i += 2) { world(line[i], line[i + 1], t); openLines.push(t.x, t.y, t.z); world(line[i + 2], line[i + 3], t); openLines.push(t.x, t.y, t.z); }
    for (let i = 0; i < flat.length; i += 1) snap.push(flat[i]);
    report.push({ name, closed: loops.length, open: open.length, area_mm2: Math.round(area * 1e8) / 100, colour: `#${colour.getHexString()}`,
      loops: loops.map((l) => l.map((x) => Math.round(x * 1e6) / 1e3)), open_lines: open.map((l) => l.map((x) => Math.round(x * 1e6) / 1e3)) });
  }
  // Larger faces first, so that a part inside another part shows on top of it.
  faces.sort((x, y) => y.area - x.area).forEach((face, order) => {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(face.positions, 3));
    const mesh = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ color: face.colour, side: THREE.DoubleSide, depthFunc: THREE.LessEqualDepth, toneMapped: false }));
    mesh.renderOrder = 500 + order; mesh.userData = { cap: true, name: face.name };
    group.add(mesh);
  });
  const lines = (list, material, order) => {
    if (!list.length) return;
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(list, 3));
    const object = new THREE.LineSegments(geometry, material);
    object.renderOrder = order; object.userData = { cap: true };
    group.add(object);
  };
  outlineMaterial.depthFunc = THREE.LessEqualDepth; openMaterial.depthFunc = THREE.LessEqualDepth;
  lines(outline, outlineMaterial, 100000); lines(openLines, openMaterial, 100001);
  report.sort((x, y) => (x.name < y.name ? -1 : 1));
  return { group, parts: report, snap: new Float32Array(snap), basis: { origin: origin.toArray(), u: u.toArray(), v: v.toArray(), normal: plane.normal.toArray() }, triangles };
}

export function disposeCaps(group) {
  group.traverse((o) => { if (o.geometry) o.geometry.dispose(); if (o.isMesh && o.material) o.material.dispose(); });
  if (group.parent) group.parent.remove(group);
}

// The point of the cut's edge lines nearest to a place in the plane (metres), or null when none is within reach.
// For the second point of a measure: the foot of the perpendicular from the first point on the edge line that was
// tapped, when that foot lies on the line's piece (or its straight continuation within reach). This measures a
// wall square to its skin, wherever along the skin the second finger lands.
export function squareFoot(snap, i, fromU, fromV, tapU, tapV, reach) {
  const ax = snap[i], ay = snap[i + 1], dx = snap[i + 2] - ax, dy = snap[i + 3] - ay, len = dx * dx + dy * dy;
  if (len <= 0) return null;
  const k = ((fromU - ax) * dx + (fromV - ay) * dy) / len, qx = ax + dx * k, qy = ay + dy * k;
  return Math.hypot(qx - tapU, qy - tapV) <= reach ? [qx, qy] : null;
}

export function snapToEdges(snap, pu, pv, reach) {
  let best = null, bestD = reach * reach;
  for (let i = 0; i + 3 < snap.length; i += 4) {
    const ax = snap[i], ay = snap[i + 1], bx = snap[i + 2], by = snap[i + 3], dx = bx - ax, dy = by - ay, len = dx * dx + dy * dy;
    const k = len > 0 ? Math.max(0, Math.min(1, ((pu - ax) * dx + (pv - ay) * dy) / len)) : 0;
    const qx = ax + dx * k, qy = ay + dy * k, d = (qx - pu) * (qx - pu) + (qy - pv) * (qy - pv);
    if (d < bestD) { bestD = d; best = [qx, qy, i]; }
  }
  return best;
}
