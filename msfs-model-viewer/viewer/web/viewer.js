// Model viewer. One page for people and for the shot command; both work from the same view spec.
// The spec is in the link after #s= (JSON, base64url). The server turns a short spec into a full one.
import * as THREE from 'three';
import { Nav } from './nav.js';
import { cutPlanes, buildCaps, disposeCaps, planeAxes, snapToEdges, squareFoot } from './cut.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

const $ = (id) => document.getElementById(id);
const query = new URLSearchParams(location.search);
const shotToken = query.get('shot');
const canvas = $('c');
if (shotToken) document.body.classList.add('shot');

const encodeSpec = (spec) => btoa(unescape(encodeURIComponent(JSON.stringify(spec)))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const decodeSpec = (text) => JSON.parse(decodeURIComponent(escape(atob(text.replace(/-/g, '+').replace(/_/g, '/')))));
// The page and the server must be of one version. If not (the page stayed open over an update, or the server is
// just being changed), the page says so and offers a reload; it shows no error text for that.
const pageVersion = (document.querySelector('meta[name=view-version]') || {}).content || '';
let stale = false;
function checkVersion(reply) {
  const server = reply.headers.get('X-View-Version');
  if (stale || shotToken || !server || !pageVersion || pageVersion === '__VIEW_VERSION__' || server === pageVersion) return;
  stale = true;
  const again = sessionStorage.getItem('viewReloadedFor') === server;      // a reload did not help: the server itself is behind
  $('stale').textContent = again ? 'The viewer is being updated. Tap to try again in a minute.' : 'The page was updated, tap to reload';
  $('stale').style.display = 'block'; $('fault').style.display = 'none';
  $('stale').onclick = () => { sessionStorage.setItem('viewReloadedFor', server); location.reload(); };
}
async function api(path, body) {
  const reply = await fetch(path, body === undefined ? {} : { method: 'POST', body: JSON.stringify(body) });
  checkVersion(reply);
  const data = await reply.json();
  if (!reply.ok && stale) throw new Error('stale page');
  if (!reply.ok) throw new Error(data.error || `${path}: ${reply.status}`);
  return data;
}

// At most sixteen requests at a time. Over the private network the browser would send hundreds at once and the proxy answers 502.
{
  const plain = window.fetch.bind(window), waiting = [];
  let running = 0;
  const next = () => { if (running < 16 && waiting.length) { running += 1; waiting.shift()(); } };
  window.fetch = (...args) => new Promise((resolve, reject) => {
    waiting.push(() => plain(...args).then(resolve, reject).finally(() => { running -= 1; next(); }));
    next();
  });
}

const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true, powerPreference: 'high-performance' });
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.setScissorTest(true);
renderer.localClippingEnabled = true;
// The room that metal reflects costs a few hundred ms to make: it comes after the first picture.
let environment = null;
function makeEnvironment() {
  if (environment) return;
  environment = new THREE.PMREMGenerator(renderer).fromScene(new RoomEnvironment(), 0.03).texture;
  for (const side of Object.values(sides)) side.scene.environment = environment;
  draw();
}
const bootTimes = { module: Math.round(performance.now()) };
let camera = new THREE.PerspectiveCamera(45, 1, 0.05, 300);
let nav = null;
let setMode = null;
let homeCamera = null;   // the named view that Home goes back to
let spec = null;       // the full spec that is on the screen
let reply = null;      // last answer of /api/resolve
let viewHeight = 1;    // metres across the picture height, orthographic
let info = null;
let needsDraw = true;
let stats = '';
let shown = false;   // a model is on the screen and the camera is set

const clay = new THREE.MeshStandardMaterial({ color: 0x7d838b, roughness: 0.7, metalness: 0, side: THREE.DoubleSide });
const edgeLines = new THREE.LineBasicMaterial({ color: 0x0b0e12 });
const wire = new THREE.MeshBasicMaterial({ color: 0x1b2430, wireframe: true });
const pale = new THREE.MeshStandardMaterial({ color: 0xaab2bd, roughness: 1, metalness: 0, transparent: true, opacity: 0.16, depthWrite: false, side: THREE.DoubleSide });
const zebra = new THREE.ShaderMaterial({
  side: THREE.DoubleSide,
  clipping: true,
  vertexShader: `#include <clipping_planes_pars_vertex>
    varying vec3 vN; varying vec3 vP;
    void main() { vN = normalize(mat3(modelMatrix) * normal); vec4 w = modelMatrix * vec4(position, 1.0); vP = w.xyz; vec4 mvPosition = viewMatrix * w; gl_Position = projectionMatrix * mvPosition;
      #include <clipping_planes_vertex>
    }`,
  fragmentShader: `#include <clipping_planes_pars_fragment>
    varying vec3 vN; varying vec3 vP; uniform vec3 uDir; uniform float uOrtho;
    void main() {
      #include <clipping_planes_fragment>
      vec3 n = normalize(vN); vec3 v = mix(normalize(vP - cameraPosition), uDir, uOrtho); if (dot(n, v) > 0.0) n = -n;
      vec3 r = reflect(v, n); float a = atan(r.y, length(r.xz)) * 14.0; float s = smoothstep(0.45, 0.55, abs(fract(a) - 0.5) * 2.0);
      gl_FragColor = vec4(vec3(mix(0.04, 0.96, s)), 1.0); }`,
  uniforms: { uDir: { value: new THREE.Vector3(0, 0, -1) }, uOrtho: { value: 0 } },
});

function fixMaterial(material, mesh) {
  const ext = (material.userData && material.userData.gltfExtensions) || {};
  if (material.normalScale) material.normalScale.y = -Math.abs(material.normalScale.y); // DirectX normal maps
  const order = ext.ASOBO_material_draw_order ? ext.ASOBO_material_draw_order.drawOrderOffset : 0;
  if (ext.ASOBO_material_geometry_decal) {
    material.transparent = true; material.depthWrite = false; material.polygonOffset = true;
    material.polygonOffsetFactor = -2; material.polygonOffsetUnits = -2 - order / 10;
    mesh.renderOrder = 10 + order;
  } else if (order) mesh.renderOrder = order;
  if (ext.ASOBO_material_glass_v2) {
    material.transparent = true; material.depthWrite = false;
    material.opacity = Math.min(material.opacity, 0.28); material.roughness = Math.min(material.roughness, 0.08);
    mesh.renderOrder = 200;
  }
}

const plainMaterial = new THREE.MeshStandardMaterial({ color: 0x9aa0a6, roughness: 0.8, metalness: 0, name: 'no material' });
plainMaterial.userData.entry = { name: 'no material', textures: {} };
async function fetchOk(url) {
  for (let attempt = 0; ; attempt += 1) {
    try { const r = await fetch(url); if (r.ok) return r; if (attempt >= 2) throw new Error(`${url.split('/').pop()}: ${r.status}`); } catch (e) { if (attempt >= 2) throw e; }
    await new Promise((r) => setTimeout(r, 400 * (attempt + 1)));
  }
}

function makeMaterial(entry, colors) {
  const material = new THREE.MeshStandardMaterial({ name: entry.name, metalness: entry.metalness, roughness: entry.roughness,
    side: entry.doubleSided ? THREE.DoubleSide : THREE.FrontSide, transparent: entry.alphaMode === 'BLEND', opacity: entry.color[3],
    alphaTest: entry.alphaMode === 'MASK' ? entry.alphaCutoff : 0 });
  material.color.setRGB(entry.color[0], entry.color[1], entry.color[2]);
  material.emissive.setRGB(entry.emissive[0], entry.emissive[1], entry.emissive[2]);
  material.userData = { gltfExtensions: entry.extensions, entry, base: material.color.clone() };
  // Until its colour map is here, a material wears the mean colour of that map: the coarse first picture.
  const mean = entry.textures.map && colors[entry.textures.map];
  if (mean) material.color.multiply(new THREE.Color().setRGB(mean[0], mean[1], mean[2], THREE.SRGBColorSpace));
  return material;
}

// Geometry from the bytes of a piece: 16 bit places on the piece's own grid, 8 bit normals, float UV, index.
function readGeometry(buffer, start, piece) {
  let o = start; const v = piece.vertices, t = piece.triangles;
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(new Uint16Array(buffer, o, v * 4), 4)); o += v * 8;
  geometry.setAttribute('normal', new THREE.BufferAttribute(new Int8Array(buffer, o, v * 4), 4, true)); o += v * 4;
  if (piece.uv) { geometry.setAttribute('uv', new THREE.BufferAttribute(new Float32Array(buffer, o, v * 2), 2)); o += v * 8; }
  const index = piece.wide ? new Uint32Array(buffer, o, t * 3) : new Uint16Array(buffer, o, t * 3);
  o += Math.ceil(t * 3 * (piece.wide ? 4 : 2) / 4) * 4;
  geometry.setIndex(new THREE.BufferAttribute(index, 1));
  return { geometry, index, end: o };
}

// Pieces that are files of their own are kept by the sum of their content. OLD and NEW share every piece that did not change.
const pieceStore = new Map();
const pieceUse = new Map();     // hash -> [last use, triangles]
let pieceTick = 0;
// The store keeps pieces of parts seen before, so that going back is quick. It has a limit: beyond it the pieces
// that no shown side uses go, oldest first, and the card gets their memory back.
const PIECE_LIMIT = matchMedia('(pointer: coarse)').matches ? 3e6 : 12e6;     // triangles
function trimPieces() {
  const inUse = new Set();
  for (const side of [sides.new, sides.old]) if (side.root && side.manifest) for (const chunk of side.manifest.chunks) for (const piece of chunk.pieces) if (piece.hash) inUse.add(piece.hash);
  let total = 0;
  for (const [, use] of pieceUse) total += use[1];
  if (total <= PIECE_LIMIT) return 0;
  let freed = 0;
  for (const [hash] of [...pieceUse].sort((x, y) => x[1][0] - y[1][0])) {
    if (total <= PIECE_LIMIT) break;
    if (inUse.has(hash)) continue;
    const entry = pieceStore.get(hash);
    pieceStore.delete(hash); total -= pieceUse.get(hash)[1]; pieceUse.delete(hash); freed += 1;
    if (entry) entry.then((read) => read.geometry.dispose()).catch(() => {});
  }
  return freed;
}
function pieceGeometry(piece) {
  pieceUse.set(piece.hash, [pieceTick += 1, piece.triangles || 0]);
  if (!pieceStore.has(piece.hash)) {
    pieceStore.set(piece.hash, fetchOk(`/blob/${piece.hash}`).then((r) => r.arrayBuffer()).then((buffer) => {
      const read = readGeometry(buffer, 0, piece);
      return { geometry: read.geometry, index: read.index, ids: new Uint32Array(buffer, read.end, piece.triangles) };
    }).catch((e) => { pieceStore.delete(piece.hash); throw e; }));
  }
  return pieceStore.get(piece.hash);
}

// A neighbour is drawn only inside the box of the part: its material is a twin with six cutting planes.
function boxPlanes(box) {
  if (!box) return null;
  const [lo, hi] = box;
  return [new THREE.Plane(new THREE.Vector3(1, 0, 0), -lo[0]), new THREE.Plane(new THREE.Vector3(-1, 0, 0), hi[0]),
    new THREE.Plane(new THREE.Vector3(0, 1, 0), -lo[1]), new THREE.Plane(new THREE.Vector3(0, -1, 0), hi[1]),
    new THREE.Plane(new THREE.Vector3(0, 0, 1), -lo[2]), new THREE.Plane(new THREE.Vector3(0, 0, -1), hi[2])];
}
function twin(material, planes) {
  if (!planes) return material;
  if (!material.userData.twin) {
    const copy = material.clone();
    copy.userData = { ...material.userData, twin: null, origin: material };
    copy.clippingPlanes = planes;
    material.userData.twin = copy;
  }
  return material.userData.twin;
}

async function makePiece(piece, manifest, materials, whole) {
  let shared;
  if (whole) { const read = readGeometry(whole, piece.offset, piece); shared = { geometry: read.geometry, index: read.index, ids: new Uint32Array(whole, read.end, piece.triangles) }; }
  else shared = await pieceGeometry(piece);
  const group = manifest.groups[piece.group];
  // The mesh has its own geometry object over the shared buffers, so that hiding a part on one side leaves the other alone.
  const geometry = new THREE.BufferGeometry();
  for (const [name, attribute] of Object.entries(shared.geometry.attributes)) geometry.setAttribute(name, attribute);
  geometry.setIndex(shared.geometry.index);
  const base = materials[group.material] || plainMaterial;
  const mesh = new THREE.Mesh(geometry, group.role === 'neighbour' ? twin(base, manifest.planes) : base);
  mesh.position.set(...piece.origin); mesh.scale.setScalar(piece.step);
  mesh.userData = { material: mesh.material, ids: shared.ids, shownIds: shared.ids, fullIndex: shared.index, sharedIndex: shared.geometry.index,
    names: piece.nodes, piece: true, neighbour: group.role === 'neighbour', clipBox: group.role === 'neighbour' ? manifest.planes : null };
  fixMaterial(mesh.material, mesh);
  mesh.userData.order = mesh.renderOrder;
  return mesh;
}

const textureStore = new Map();   // key of the source file | edge | kind -> promise of a texture, shared by OLD and NEW

class Side {
  constructor() {
    this.scene = new THREE.Scene(); this.scene.environment = environment; this.id = null; this.root = null; this.token = 0;
    this.meshes = []; this.byName = new Map(); this.clips = []; this.mixer = null; this.manifest = null; this.textures = Promise.resolve([]);
    const sun = new THREE.DirectionalLight(0xfff4e0, 2.2); sun.position.set(3, 6, 4);
    const fill = new THREE.DirectionalLight(0xdfe9ff, 0.9); fill.position.set(-2, -5, 3); // from below, so that a bay roof is lit
    this.scene.add(sun, fill, new THREE.HemisphereLight(0xdfe9ff, 0x6b6558, 0.9));
  }
  clear() {
    if (!this.root) return;
    this.scene.remove(this.root);
    this.root.traverse((o) => { if (o.isMesh && !o.userData.piece) o.geometry.dispose(); });   // pieces stay in the store
    for (const m of this.materials || []) m.dispose();   // textures stay in the store: the other side or the next load uses them
    this.root = null; this.id = null; this.meshes = []; this.materials = []; this.mixer = null; this.token += 1;
    if (this.byName && this.byName.clear) this.byName.clear();
  }
  // hooks.first() after the first chunk is on the screen, hooks.more() after each further file.
  async load(pack, edge, hooks) {
    if (this.id === pack.id && this.edge === edge) return false;
    const token = this.token + 1, base = `${location.origin}/pack/${pack.id}`, t0 = performance.now();
    const manifest = await (await fetchOk(`${base}/manifest.json`)).json();
    let colors = {};
    try { colors = await (await fetchOk(`/colors/${pack.id}`)).json(); } catch (e) { /* grey until the maps come */ }
    manifest.planes = boxPlanes(manifest.clip_box);
    const root = new THREE.Group(), materials = manifest.materials.map((m) => makeMaterial(m, colors)), meshes = [];
    const addChunk = async (chunk, each) => {
      // A chunk is one file with all its pieces, or a list of pieces that are files of their own.
      const whole = chunk.blob ? await (await fetchOk(`/blob/${chunk.blob}`)).arrayBuffer() : null;
      await Promise.all(chunk.pieces.map(async (piece) => {
        const mesh = await makePiece(piece, manifest, materials, whole);
        root.add(mesh); meshes.push(mesh); if (each) each();
      }));
    };
    if (manifest.chunks.length) await addChunk(manifest.chunks[0]);
    this.clear();
    this.token = token; this.root = root; this.id = pack.id; this.edge = edge; this.manifest = manifest; this.materials = materials; this.meshes = meshes;
    this.byName = new Map(); this.clips = []; this.mixer = null; this.times = { first: Math.round(performance.now() - t0) };
    this.scene.add(root);
    hooks.first();
    // Pictures for what is on the screen start now, beside the rest of the shapes; a second pass takes what came later.
    const early = this.loadTextures(pack.id, edge, token, hooks).catch(() => []);
    const rest = (async () => { for (const chunk of manifest.chunks.slice(1)) { await addChunk(chunk, () => { if (token === this.token) hooks.more(); }); } })();
    const moving = manifest.dynamic ? (async () => {
      const [{ GLTFLoader }, bytes] = await Promise.all([import('three/addons/loaders/GLTFLoader.js'),
        manifest.attached ? fetchOk(`/blob/${manifest.attached.blob}`).then((r) => r.arrayBuffer()) : null]);
      const gltf = await new GLTFLoader().loadAsync(`${base}/${manifest.dynamic}`);
      if (token !== this.token) return;
      // Rigid moving parts: quantized pieces, each hung under its node.
      for (const piece of manifest.attached ? manifest.attached.pieces : []) {
        const node = await gltf.parser.getDependency('node', piece.node);
        const mesh = new THREE.Mesh(readGeometry(bytes, piece.offset, piece).geometry, materials[piece.material] || plainMaterial);
        mesh.position.set(...piece.origin); mesh.scale.setScalar(piece.step);
        node.add(mesh);
      }
      const own = new Set();
      gltf.scene.traverse((o) => {
        const name = o.userData.name || o.name;
        if (name) { if (!this.byName.has(name)) this.byName.set(name, []); this.byName.get(name).push(o); }
        if (!o.isMesh) return;
        if (o.material.userData && 'view_material' in o.material.userData) { own.add(o.material); o.material = materials[o.material.userData.view_material] || plainMaterial; }
        o.userData.material = o.material;
        fixMaterial(o.material, o); o.userData.order = o.renderOrder; meshes.push(o);
        let n = o; while (n && n !== gltf.scene) { if (n.userData.view_role === 'neighbour') o.userData.neighbour = true; n = n.parent; }
        if (o.userData.neighbour) { o.material = twin(o.material, manifest.planes); o.userData.material = o.material; o.userData.clipBox = manifest.planes; }
      });
      for (const m of own) m.dispose();
      root.add(gltf.scene); this.moving = gltf.scene;
      this.clips = gltf.animations; this.mixer = new THREE.AnimationMixer(gltf.scene);
      hooks.more();
    })() : null;
    await Promise.all([rest, moving]);
    this.times.geometry = Math.round(performance.now() - t0);
    this.textures = early.then(() => this.loadTextures(pack.id, edge, token, hooks)).then((failed) => { this.times.textures = Math.round(performance.now() - t0); return failed; });
    return true;
  }
  // Colour maps first, the most used first; then normal and surface maps. Returns the names that failed.
  // Textures come in bundles and are kept by the key of their source file, so OLD and NEW share what is the same.
  async loadTextures(packId, edge, token, hooks) {
    const keys = await (await fetchOk(`/texkeys/${packId}`)).json();
    this.textureKeys = keys;
    const uses = new Map(), count = new Map();
    for (const mesh of this.meshes) { const g = mesh.geometry, m = mesh.userData.material.userData.origin || mesh.userData.material; count.set(m, (count.get(m) || 0) + (g.index ? g.index.count : 0)); }
    for (const material of this.materials) {
      for (const [slot, name] of Object.entries(material.userData.entry.textures)) {
        const color = slot === 'map' || slot === 'emissiveMap';
        const id = `${color ? 'c' : 'd'}|${name}`;
        if (!uses.has(id)) uses.set(id, { name, color, weight: 0, targets: [], first: false });
        const use = uses.get(id); use.targets.push([material, slot]); use.weight += count.get(material) || 0; use.first = use.first || slot === 'map';
      }
    }
    const jobs = [...uses.values()].filter((u) => u.weight > 0 && keys[u.name]).sort((a, b) => (b.first - a.first) || b.weight - a.weight);
    const failed = [...uses.values()].filter((u) => u.weight > 0 && !keys[u.name]).map((u) => u.name);
    const put = (job, texture) => {
      for (const [first, slot] of job.targets) {
        for (const material of [first, first.userData.twin].filter(Boolean)) {
          if (slot === 'ormMap') { material.roughnessMap = texture; material.metalnessMap = texture; } else material[slot] = texture;
          if (slot === 'map') material.color.copy(material.userData.base);
          if (slot === 'normalMap') material.normalScale.set(material.userData.entry.normalScale, -material.userData.entry.normalScale); // DirectX
          material.needsUpdate = true;
        }
      }
    };
    const cacheKey = (job) => `${keys[job.name]}|${edge}|${job.color ? 'c' : 'd'}`;
    const batches = [];
    let batch = [];
    for (const job of jobs) {
      if (textureStore.has(cacheKey(job))) continue;
      batch.push(job);
      if (batch.length === 24) { batches.push(batch); batch = []; }
    }
    if (batch.length) batches.push(batch);
    for (const group of batches) {
      const names = [...new Set(group.map((j) => j.name))];
      const loading = (async () => {
        const reply = await fetch('/api/texbundle', { method: 'POST', body: JSON.stringify({ pack: packId, edge, names }) });
        if (!reply.ok) throw new Error(`textures: ${reply.status}`);
        const data = await reply.arrayBuffer(), view = new DataView(data), bitmaps = new Map();
        let o = 4;
        await Promise.all(names.map((name) => { const n = view.getUint32(o, true); const blob = new Blob([new Uint8Array(data, o + 4, n)], { type: 'image/webp' }); o += 4 + n;
          return createImageBitmap(blob, { imageOrientation: 'none', premultiplyAlpha: 'none' }).then((b) => bitmaps.set(name, b)); }));
        return bitmaps;
      })();
      for (const job of group) {
        textureStore.set(cacheKey(job), loading.then((bitmaps) => {
          const texture = new THREE.Texture(bitmaps.get(job.name));
          texture.flipY = false; texture.wrapS = texture.wrapT = THREE.RepeatWrapping; texture.anisotropy = 4;
          texture.colorSpace = job.color ? THREE.SRGBColorSpace : THREE.NoColorSpace; texture.needsUpdate = true;
          return texture;
        }));
      }
    }
    await Promise.all(jobs.map((job) => textureStore.get(cacheKey(job)).then((texture) => { if (token === this.token) { put(job, texture); hooks.more(); } },
      () => { textureStore.delete(cacheKey(job)); failed.push(job.name); })));
    return failed;
  }
  apply(state, full) {
    const pattern = (p) => new RegExp('^' + p.replace(/[.+?^${}()|[\]\\]/g, '\\$&').replace(/\*/g, '.*') + '$');
    const hide = full.hide.map(pattern), only = full.isolate.map(pattern);
    const hidden = new Set(state.hidden);
    const wanted = (name) => !hide.some((p) => p.test(name)) && (!only.length || only.some((p) => p.test(name)));
    // Moving parts: whole nodes.
    const keep = new Set();
    if (this.moving) {
      this.moving.traverse((o) => { const name = o.userData.name || o.name; o.visible = !hidden.has(name) && !hide.some((p) => p.test(name)); });
      if (only.length) this.moving.traverse((o) => { if (only.some((p) => p.test(o.userData.name || o.name))) o.traverse((c) => keep.add(c)); });
    }
    // Static parts: triangles carry the number of their node.
    const filter = hide.length || only.length;
    for (const m of this.meshes) {
      if (m.userData.piece) {
        const u = m.userData;
        m.visible = true;
        if (!filter) { if (u.filtered) { m.geometry.setIndex(u.sharedIndex); u.shownIds = u.ids; u.filtered = false; } }
        else {
          const nodeShown = u.names.map(wanted);
          let n = 0; for (let i = 0; i < u.ids.length; i += 1) if (nodeShown[u.ids[i]]) n += 1;
          if (n === u.ids.length) { if (u.filtered) { m.geometry.setIndex(u.sharedIndex); u.shownIds = u.ids; u.filtered = false; } continue; }
          const index = new u.fullIndex.constructor(n * 3), ids = new Uint32Array(n);
          for (let i = 0, k = 0; i < u.ids.length; i += 1) if (nodeShown[u.ids[i]]) { index.set(u.fullIndex.subarray(i * 3, i * 3 + 3), k * 3); ids[k] = u.ids[i]; k += 1; }
          m.geometry.setIndex(new THREE.BufferAttribute(index, 1)); u.shownIds = ids; u.filtered = true; m.visible = n > 0;
        }
      } else if (only.length && !keep.has(m)) m.visible = false;
    }
    if (this.mixer) {
      this.mixer.stopAllAction();
      for (const clip of this.clips) {
        if (!(clip.name in state.poses)) continue;
        const action = this.mixer.clipAction(clip);
        action.setLoop(THREE.LoopOnce); action.clampWhenFinished = true; action.play(); action.paused = true;
        action.time = clip.duration * state.poses[clip.name];
      }
      this.mixer.update(0);
    }
    const material = { clay, zebra, wire: clay }[full.mode];
    const planes = this.manifest.planes;
    for (const m of this.meshes) {
      m.renderOrder = m.userData.order;
      m.material = material ? (m.userData.neighbour ? twin(material, planes) : material) : m.userData.material;
      if (m.userData.neighbour && full.neighbours === 'hidden') m.visible = false;
      if (m.userData.neighbour && full.neighbours === 'pale') { m.material = twin(pale, planes); m.renderOrder = 500; }
      // Wire: the edges where the surface turns by more than 25 degrees, not every triangle. Made once for a mesh.
      if (full.mode === 'wire' && !m.userData.edges && !m.isSkinnedMesh && m.geometry.index && m.geometry.index.count < 900000) {
        m.userData.edges = new THREE.LineSegments(new THREE.EdgesGeometry(m.geometry, 25), edgeLines);
        m.userData.edges.raycast = () => {};
        m.add(m.userData.edges);
      }
      if (m.userData.edges) m.userData.edges.visible = full.mode === 'wire' && !m.userData.neighbour;
    }
    this.scene.background = new THREE.Color(full.background);
  }
  // Name of the node under a hit of the raycaster, and how many triangles it has in all.
  nodeAt(hit) {
    const m = hit.object;
    if (m.userData.piece) {
      const name = m.userData.names[m.userData.shownIds[hit.faceIndex]]; let triangles = 0;
      for (const p of this.meshes) {
        if (!p.userData.piece) continue;
        const k = p.userData.names.indexOf(name), ids = p.userData.ids;
        if (k >= 0) for (let i = 0; i < ids.length; i += 1) if (ids[i] === k) triangles += 1;
      }
      return { name, triangles };
    }
    let named = m; while (named && !named.userData.name) named = named.parent;
    const g = m.geometry;
    return { name: named ? named.userData.name : m.name, triangles: Math.round((g.index ? g.index.count : g.attributes.position.count) / 3) };
  }
}
const sides = { new: new Side(), old: new Side() };
window.viewDebug = { sides, THREE, get spec() { return spec; }, get camera() { return camera; }, draws: () => renderer.info.render.calls, boot: bootTimes, pieces: () => ({ kept: pieceStore.size, limit: PIECE_LIMIT, trim: trimPieces }), get nav() { return nav; }, cut: () => ({ new: sides.new.cutInfo || [], old: sides.old.cutInfo || [] }), get measure() { return measure; }, get notes() { return notes; }, flushNotes: () => flushNotes(), loadNotes: () => loadNotes(), setCut: (c) => setCut(c), currentSpec: () => currentSpec(),
  // Turn the camera for a number of frames and give the mean and the worst time of a frame in ms.
  spin: (frames = 120) => new Promise((resolve) => {
    const times = []; let last = performance.now(), n = 0;
    const step = () => {
      camera.position.sub(nav.target).applyAxisAngle(new THREE.Vector3(0, 1, 0), 0.02).add(nav.target); camera.lookAt(nav.target); camera.updateMatrixWorld();
      drawNow(); renderer.getContext().finish();
      const now = performance.now(); times.push(now - last); last = now; n += 1;
      if (n < frames) requestAnimationFrame(step); else { times.shift(); resolve({ mean_ms: times.reduce((a, c) => a + c, 0) / times.length, worst_ms: Math.max(...times), frames: times.length }); }
    };
    requestAnimationFrame(step);
  }) }; // for tests and queries

function setCamera(c, size) {
  const aspect = size[0] / size[1];
  const up = new THREE.Vector3(...c.up);
  if (c.type === 'perspective') {
    camera = new THREE.PerspectiveCamera(c.vfov, aspect, c.near, c.far);
    camera.position.set(...c.eye); camera.up.copy(up); camera.lookAt(...c.target);
    nav.attach(camera, new THREE.Vector3(...c.target));
  } else {
    viewHeight = c.mm_per_px / 1000 * size[1];
    const d = new THREE.Vector3(...c.direction).normalize(), centre = new THREE.Vector3(...c.centre);
    // The eye stands behind the centre and looks along the direction, whatever near is (0 or more than 0 too);
    // near and far stay the cut planes that the spec names, measured from the centre.
    const back = Math.max(1, -c.near);
    camera = new THREE.OrthographicCamera(-viewHeight * aspect / 2, viewHeight * aspect / 2, viewHeight / 2, -viewHeight / 2, c.near + back, c.far + back);
    camera.position.copy(centre).addScaledVector(d, -back); camera.up.copy(up); camera.lookAt(centre);
    nav.attach(camera, centre);
  }
  camera.updateMatrixWorld();
  asSet = { key: cameraKey(), size: [...size], camera: JSON.parse(JSON.stringify(c)) };
}

let asSet = null;      // the camera as the spec gave it, to hand it back unchanged while nobody moved it
function cameraKey() { return camera.matrixWorld.elements.join(',') + '|' + camera.zoom + '|' + nav.target.toArray().join(','); }

// Keep the cut planes round the model while the eye moves, so that a walk into the cockpit is not cut away.
function fitDepth() {
  if (!camera.isPerspectiveCamera || !reply || (asSet && asSet.key === cameraKey())) return;
  const box = reply.packs.new, lo = new THREE.Vector3(...box.box_min), hi = new THREE.Vector3(...box.box_max);
  const d = camera.position.distanceTo(lo.clone().add(hi).multiplyScalar(0.5)), radius = lo.distanceTo(hi) / 2 + 3;
  camera.near = Math.max(0.02, Math.min(d - radius, camera.position.distanceTo(nav.target) * 0.2)); camera.far = d + radius;
  camera.updateProjectionMatrix();
}

// The camera on the screen, written as numbers of the spec.
function readCamera(size) {
  if (asSet && asSet.key === cameraKey() && asSet.size[0] === size[0] && asSet.size[1] === size[1]) return JSON.parse(JSON.stringify(asSet.camera));
  const r = (v) => [v.x, v.y, v.z].map((n) => Math.round(n * 1e5) / 1e5);
  const box = reply.packs.new, lo = new THREE.Vector3(...box.box_min), hi = new THREE.Vector3(...box.box_max);
  const radius = lo.distanceTo(hi) / 2 + 3, mid = lo.clone().add(hi).multiplyScalar(0.5);
  if (camera.isPerspectiveCamera) {
    const d = camera.position.distanceTo(mid);
    return { type: 'perspective', eye: r(camera.position), target: r(nav.target), up: [0, 1, 0], vfov: camera.fov,
      near: Math.round(camera.near * 1000) / 1000, far: Math.round(Math.max(camera.far, d + radius) * 1000) / 1000 };
  }
  const d = camera.getWorldDirection(new THREE.Vector3());
  const reach = Math.round((mid.distanceTo(nav.target) + radius) * 1000) / 1000;
  return { type: 'orthographic', centre: r(nav.target), direction: r(d), up: r(camera.up),
    mm_per_px: Math.round(viewHeight / camera.zoom / size[1] * 1e7) / 1e4, near: -reach, far: reach };
}

function paneSize() {
  const w = renderer.domElement.width, h = renderer.domElement.height;
  return spec && spec.layout === 'pair' ? [Math.floor(w / 2), h] : [w, h];
}

let diffTargets = null;
const diffScene = new THREE.Scene(), diffCamera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
const diffMaterial = new THREE.ShaderMaterial({
  uniforms: { a: { value: null }, b: { value: null } }, depthTest: false,
  vertexShader: 'varying vec2 u; void main() { u = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }',
  fragmentShader: `varying vec2 u; uniform sampler2D a; uniform sampler2D b;
    void main() { vec3 x = texture2D(a, u).rgb, y = texture2D(b, u).rgb; float d = max(max(abs(x.r - y.r), abs(x.g - y.g)), abs(x.b - y.b));
      float grey = dot(y, vec3(0.3, 0.6, 0.1)) * 0.35 + 0.1; gl_FragColor = vec4(mix(vec3(grey), vec3(1.0, 0.1, 0.5), smoothstep(0.02, 0.12, d)), 1.0); }`,
});
diffScene.add(new THREE.Mesh(new THREE.PlaneGeometry(2, 2), diffMaterial));

function drawNow() {
  if (!spec || !sides.new.root) return;
  const w = renderer.domElement.width, h = renderer.domElement.height;
  const a = sides.new, b = sides.old.root ? sides.old : sides.new;
  const size = paneSize(), aspect = size[0] / size[1];
  if (!shotToken && camera.isPerspectiveCamera) { const c = readCamera(size); camera.near = c.near; camera.far = c.far; }
  if (camera.isPerspectiveCamera) camera.aspect = aspect; else { camera.left = -viewHeight * aspect / 2; camera.right = viewHeight * aspect / 2; }
  camera.updateProjectionMatrix();
  zebra.uniforms.uOrtho.value = camera.isOrthographicCamera ? 1 : 0;
  camera.getWorldDirection(zebra.uniforms.uDir.value);
  // three.js takes viewport and scissor in page pixels and multiplies by the pixel ratio itself.
  const k = renderer.getPixelRatio();
  const pane = (side, x, pw, vx, vw) => { renderer.setViewport(vx / k, 0, vw / k, h / k); renderer.setScissor(x / k, 0, pw / k, h / k); renderer.render(side.scene, camera); };
  renderer.setRenderTarget(null);
  if (spec.layout === 'pair') { pane(b, 0, size[0], 0, size[0]); pane(a, w - size[0], size[0], w - size[0], size[0]); }
  else if (spec.layout === 'wipe') { const x = Math.round(w * spec.split); pane(b, 0, x, 0, w); pane(a, x, w - x, 0, w); }
  else if (spec.layout === 'diff') {
    if (!diffTargets || diffTargets[0].width !== w || diffTargets[0].height !== h) {
      if (diffTargets) diffTargets.forEach((target) => target.dispose());
      diffTargets = [new THREE.WebGLRenderTarget(w, h), new THREE.WebGLRenderTarget(w, h)];
    }
    [b, a].forEach((side, i) => { diffTargets[i].scissorTest = false; renderer.setRenderTarget(diffTargets[i]); renderer.render(side.scene, camera); });
    renderer.setRenderTarget(null); diffMaterial.uniforms.a.value = diffTargets[0].texture; diffMaterial.uniforms.b.value = diffTargets[1].texture;
    const tone = renderer.toneMapping; renderer.toneMapping = THREE.NoToneMapping;
    renderer.setViewport(0, 0, w / k, h / k); renderer.setScissor(0, 0, w / k, h / k); renderer.render(diffScene, diffCamera); renderer.toneMapping = tone;
  } else pane(spec.layout === 'old' ? b : a, 0, w, 0, w);
  placePins();
}
const draw = () => { needsDraw = true; };
(function loop() { if (needsDraw) { needsDraw = false; drawNow(); } requestAnimationFrame(loop); })();

function resize() {
  const ratio = shotToken ? 1 : Math.min(devicePixelRatio || 1, 2);
  const w = shotToken && spec ? spec.size[0] : innerWidth, h = shotToken && spec ? spec.size[1] : innerHeight;
  renderer.setPixelRatio(ratio); renderer.setSize(w, h, !shotToken);
  if (shotToken) { canvas.style.width = `${w}px`; canvas.style.height = `${h}px`; }
  draw();
}

function note(text) { $('note').textContent = text; }

// What the bars cover, in picture pixels: top, right, bottom, left. A fit puts the part into the room that is left.
function inset() {
  if (shotToken) return [0, 0, 0, 0];
  const k = renderer.domElement.height / innerHeight;
  return [Math.round($('top').getBoundingClientRect().bottom * k), 0, Math.round((innerHeight - $('bar').getBoundingClientRect().top) * k), 0];
}
const fitCamera = (name, projection, scope) => ({ name, projection, scope, fill: 0.85, inset: inset() });
const partName = (part) => (part.startsWith('node:') ? part.slice(5) : part.replace(/_/g, ' ')).replace(/^./, (c) => c.toUpperCase());

function currentSpec() {
  if (!shown) return JSON.parse(JSON.stringify(spec || first));
  const full = JSON.parse(JSON.stringify(spec));
  full.size = [renderer.domElement.width, renderer.domElement.height];
  full.camera = readCamera(paneSize());
  return full;
}
let hashTimer = 0;
function saveLink() {
  if (shotToken) return;
  clearTimeout(hashTimer);
  hashTimer = setTimeout(() => history.replaceState(null, '', `#s=${encodeSpec(currentSpec())}`), 300);
}

// Open a spec, short or full. keepCamera: stay where the user is.
let opening = Promise.resolve(), busy = 0, polling = false;
function open(short, keepCamera) { busy += 1; opening = opening.then(() => openNow(short, keepCamera)).catch((e) => { if (!stale) reportFault(e.message || e); }).finally(() => { busy -= 1; }); return opening; }
async function openNow(short, keepCamera) {
  const t0 = performance.now();
  if (keepCamera && shown) short = { ...short, camera: readCamera(paneSize()) };
  if (!shotToken) short = { ...short, size: [renderer.domElement.width || 800, renderer.domElement.height || 600] };
  note('Loading');
  if (short.camera && (short.camera.name || short.camera.fit || short.camera.sim)) homeCamera = JSON.parse(JSON.stringify(short.camera));
  reply = await api('/api/resolve', short);
  spec = reply.spec;
  if (!bootTimes.resolved) bootTimes.resolved = Math.round(performance.now());
  if (!homeCamera) homeCamera = JSON.parse(JSON.stringify(spec.camera));
  const simKey = JSON.stringify(reply.sim_cameras);
  if (simKey !== fillCameras.last) fillCameras(reply.sim_cameras, simKey);
  renderer.clippingPlanes = cutPlanes(spec.cut);
  if (shotToken) resize();
  setCamera(spec.camera, shotToken ? (spec.layout === 'pair' ? [spec.size[0] / 2, spec.size[1]] : spec.size) : paneSize());
  syncControls();
  shown = true;
  const words = { new: 'new', old: 'old', wipe: 'old | new', pair: 'old beside new', diff: 'what changed' };
  const title = `${spec.new.part === 'all' ? 'Whole model' : partName(spec.new.part)} · ${words[spec.layout]}`;
  const live = ['new', 'old'].filter((k) => reply.packs[k]);
  const applyAll = () => {
    for (const k of live) if (sides[k].root && sides[k].id === reply.packs[k].id) sides[k].apply(reply.state[k], spec);
    draw();
    if (!bootTimes.first) { bootTimes.first = Math.round(performance.now()); setTimeout(makeEnvironment, 30); }
  };
  if (!reply.packs.old) sides.old.clear();
  note(`${title} · loading`);
  await Promise.all(live.map((k) => sides[k].load(reply.packs[k], spec.texture_edge, { first: applyAll, more: draw })));
  applyAll();
  trimPieces();
  applyCut();
  note(`${title} · sharpening`);
  const warnings = live.flatMap((k) => reply.state[k].warnings);
  const sharp = Promise.all(live.map((k) => sides[k].textures)).then((lists) => {
    const failed = lists.flat();
    const absent = live.flatMap((k) => reply.packs[k].missing_textures || []);
    const dropped = live.flatMap((k) => reply.state[k].not_drawn || []);
    note((dropped.length ? `${[...new Set(dropped)].length} PARTS NOT DRAWN · ` : '') + title + (failed.length + absent.length ? ` · ${failed.length + absent.length} pictures missing` : '') + (warnings.length ? ` · ${warnings.length} warnings` : ''));
    $('note').classList.toggle('bad', dropped.length > 0);
    stats = [`${reply.packs.new.triangles.toLocaleString()} triangles, ${renderer.info.render.calls} draws, ${reply.packs.new.textures} textures`,
      ...live.map((k) => `${k}: first picture ${sides[k].times.first} ms, all shapes ${sides[k].times.geometry} ms, sharp ${sides[k].times.textures} ms`),
      `${warnings.length} warnings (parts not drawn, rules of the model not run)`, ...warnings.slice(0, 40),
      `${absent.length + failed.length} pictures missing`, ...absent.slice(0, 40), ...failed.slice(0, 40)].join('\n');
    draw();
    return failed;
  });
  draw(); saveLink();
  loadNotes();
  if (shotToken) {
    makeEnvironment();
    const failed = await sharp;
    if (failed.length) throw new Error(`${failed.length} textures did not load: ${failed.slice(0, 6).join(', ')}`);
  }
  return Math.round(performance.now() - t0);
}

function fillCameras(sim, key) {
  fillCameras.last = key;
  const plain = (c) => `<option value="${c}">${c.replace(/_/g, ' ')}</option>`;
  const saved = (c) => `<option value="sim:${c.inside ? 'in' : 'out'}:${c.title.replace(/"/g, '')}">${c.title.replace(/</g, '')}</option>`;
  $('camera').innerHTML = '<option value="">Camera</option>' + (sim.length ? '<optgroup label="Simulator, inside">' + sim.filter((c) => c.inside).map(saved).join('')
    + '</optgroup><optgroup label="Simulator, outside">' + sim.filter((c) => !c.inside).map(saved).join('') + '</optgroup>' : '')
    + '<optgroup label="Fit to the part">' + info.cameras.map(plain).join('') + '</optgroup>';
}

function syncControls() {
  document.querySelectorAll('[data-layout]').forEach((b) => { b.classList.toggle('on', b.dataset.layout === spec.layout); b.disabled = b.dataset.layout !== 'new' && !spec.old; });
  $('mode').value = spec.mode; $('split').value = spec.split; $('split').style.visibility = spec.layout === 'wipe' ? 'visible' : 'hidden';
  $('proj').textContent = spec.camera.type === 'perspective' ? 'Perspective' : 'Flat (ortho)';
  $('near').textContent = { shown: 'Around: shown', pale: 'Around: pale', hidden: 'Around: hidden' }[spec.neighbours];
  if (![...$('part').options].some((o) => o.value === spec.new.part)) $('part').add(new Option(spec.new.part, spec.new.part));
  $('part').value = spec.new.part;
  $('paint').value = spec.new.paint || info.paint;
  if (![...$('which').options].some(o => o.value === spec.new.model)) $('which').add(new Option(spec.new.model, spec.new.model));
  $('which').value = spec.new.model;
  document.querySelectorAll('[data-state]').forEach((b) => b.classList.toggle('on', spec.state[b.dataset.state] > 0.5));
  const pick = (select, side) => { const options = [...select.options].filter(o => o.value && side && JSON.parse(o.value)[0] === side.dir);
    select.value = (options.find(o => JSON.parse(o.value)[2] === side.model && JSON.parse(o.value)[3] === (side.paint || info.paint)) || options[0])?.value || ''; };
  pick($('newmodel'), spec.new); pick($('oldmodel'), spec.old);
}

function buildControls() {
  $('part').innerHTML = info.parts.map((p) => `<option value="${p}">${p.replace(/_/g, ' ')}</option>`).join('');
  $('camera').innerHTML = '<option value="">Camera</option>' + info.cameras.map((c) => `<option value="${c}">${c.replace(/_/g, ' ')}</option>`).join('');
  $('states').replaceChildren();
  for (const key of Object.keys(info.state)) {
    const button = document.createElement('button');
    button.dataset.state = key;
    button.textContent = key.replace(/_/g, ' ');
    $('states').append(button);
  }
  $('oldmodel').replaceChildren(new Option('No old model', ''));
  for (const m of info.models) {
    const value = JSON.stringify([m.dir, m.base || '', m.model, m.paint || info.paint]);
    for (const id of ['newmodel', 'oldmodel']) $(id).add(new Option(m.label, value));
  }
  $('paint').onchange = e => { const s = currentSpec(); s.new.paint = e.target.value; open(s); };
  document.querySelectorAll('[data-layout]').forEach((b) => { b.onclick = () => { const s = currentSpec(); s.layout = b.dataset.layout; open(s); }; });
  document.querySelectorAll('[data-state]').forEach((b) => { b.onclick = () => { const s = currentSpec(); s.state[b.dataset.state] = s.state[b.dataset.state] > 0.5 ? 0 : 1; open(s); }; });
  $('mode').onchange = (e) => { const s = currentSpec(); s.mode = e.target.value; open(s); };
  $('split').oninput = (e) => { spec.split = parseFloat(e.target.value); draw(); saveLink(); };
  const partCamera = () => fitCamera(spec.new.part === 'all' ? 'front_left' : 'below_front_left', spec.camera.type, 'part');
  $('part').onchange = (e) => { const s = currentSpec(); s.new.part = e.target.value; if (s.old) s.old.part = e.target.value; s.camera = partCamera(); s.hide = []; s.isolate = []; open(s); };
  $('which').onchange = (e) => { const s = currentSpec(); s.new.model = e.target.value; if (s.old) s.old.model = e.target.value; s.camera = partCamera(); open(s); };
  $('camera').onchange = (e) => {
    const value = e.target.value; e.target.value = '';
    if (!value) return;
    const s = currentSpec();
    if (value.startsWith('sim:')) {
      // A saved camera of the simulator: the inside cameras need the inside model, the outside ones the whole aircraft.
      const inside = value.startsWith('sim:in:'), model = inside ? 'interior' : 'exterior';
      for (const side of [s.new, s.old]) if (side) { side.model = model; side.part = 'all'; }
      s.camera = { sim: value.slice(inside ? 7 : 8) }; s.hide = []; s.isolate = [];
    } else s.camera = fitCamera(value, spec.camera.type, spec.new.part === 'all' ? 'aircraft' : 'part');
    open(s);
  };
  $('proj').onclick = () => {
    const s = currentSpec(), c = s.camera, size = paneSize();
    if (c.type === 'perspective') {
      const eye = new THREE.Vector3(...c.eye), target = new THREE.Vector3(...c.target), dist = eye.distanceTo(target);
      const d = target.clone().sub(eye).normalize(), high = 2 * dist * Math.tan(THREE.MathUtils.degToRad(c.vfov / 2));
      s.camera = { type: 'orthographic', centre: c.target, direction: [d.x, d.y, d.z], up: c.up, mm_per_px: high / size[1] * 1000, near: -c.far, far: c.far };
    } else {
      const vfov = 40, dist = c.mm_per_px / 1000 * size[1] / 2 / Math.tan(THREE.MathUtils.degToRad(vfov / 2));
      s.camera = { type: 'perspective', eye: c.centre.map((v, i) => v - c.direction[i] * dist), target: c.centre, up: c.up, vfov, near: 0.05, far: dist + c.far };
    }
    open(s);
  };
  const side = (value, like) => { if (!value) return null; const [dir, base, model, paint] = JSON.parse(value); return { ...like, dir, base, model, paint }; };
  $('newmodel').onchange = (e) => { const s = currentSpec(); s.new = side(e.target.value, s.new); open(s); };
  $('oldmodel').onchange = (e) => { const s = currentSpec(); s.old = side(e.target.value, s.new); if (!s.old) s.layout = 'new'; else if (s.layout === 'new') s.layout = 'wipe'; open(s); };
  $('menu').onclick = () => { $('sheet').classList.toggle('open'); $('spectext').value = JSON.stringify(currentSpec(), null, 1); $('stats').textContent = stats; };
  $('near').onclick = () => { const s = currentSpec(); s.neighbours = { shown: 'pale', pale: 'hidden', hidden: 'shown' }[s.neighbours]; open(s); };
  $('closesheet').onclick = () => $('sheet').classList.remove('open');
  const copy = async (text, button) => { try { await navigator.clipboard.writeText(text); } catch (e) { $('spectext').value = text; $('spectext').select(); document.execCommand('copy'); } const old = button.textContent; button.textContent = 'Copied'; setTimeout(() => { button.textContent = old; }, 900); };
  $('copylink').onclick = (e) => copy(`${location.origin}/#s=${encodeSpec(currentSpec())}`, e.target);
  $('copyspec').onclick = (e) => copy(JSON.stringify(currentSpec()), e.target);
  $('copycmd').onclick = (e) => copy(`python -X utf8 shot.py --spec64 ${encodeSpec(currentSpec())} --out view.png`, e.target);
  $('usespec').onclick = () => { try { open(JSON.parse($('spectext').value)); $('sheet').classList.remove('open'); } catch (e) { reportFault(`The pasted spec is not JSON: ${e.message}`); } };
  $('showall').onclick = () => { const s = currentSpec(); s.hide = []; s.isolate = []; open(s); };
  $('fault').onclick = () => { $('fault').style.display = 'none'; };
  // Notes
  $('notebtn').onclick = () => { notes.wanting = !notes.wanting; $('notebtn').classList.toggle('on', notes.wanting); note(notes.wanting ? 'Tap the spot for the note.' : $('note').textContent); if (!notes.wanting && notes.draft) { notes.draft = null; $('notesheet').classList.remove('open'); buildPins(); } };
  document.querySelectorAll('[data-kind]').forEach((b) => { b.onclick = () => { notes.kind = b.dataset.kind; document.querySelectorAll('[data-kind]').forEach((o) => o.classList.toggle('on', o === b)); }; });
  $('notesend').onclick = sendNote;
  $('notecancel').onclick = () => { notes.draft = null; $('notesheet').classList.remove('open'); buildPins(); };
  $('nvclose').onclick = () => { $('noteview').classList.remove('open'); notes.open = null; };
  $('notetext').oninput = () => { $('notecount').textContent = `${$('notetext').value.length} / 2000`; };
  addEventListener('online', flushNotes);
  setInterval(flushNotes, 20000);
  setInterval(() => { if (!document.hidden && !busy) loadNotes(); }, 60000);
  flushNotes();
  // Cut panel
  $('cut').onclick = () => { $('cutpanel').classList.toggle('open'); $('pick').classList.remove('open'); showCut(); };
  $('cutclose').onclick = () => $('cutpanel').classList.remove('open');
  document.querySelectorAll('[data-cut]').forEach((b) => { b.onclick = () => {
    const normal = { sta: [0, 0, 1], bl: [1, 0, 0], wl: [0, 1, 0] }[b.dataset.cut], [lo, hi] = cutRange(normal);
    setCut(cutAt(normal, (lo + hi) / 2, spec.cut));
  }; });
  $('cuttap').onclick = () => { tapWants = tapWants === 'cut' ? null : 'cut'; $('cuttap').classList.toggle('on', tapWants === 'cut'); $('cutread').textContent = tapWants ? 'Tap the surface to cut through.' : ''; };
  $('cutpos').oninput = (e) => {
    if (!spec.cut) return;
    const [lo, hi] = cutRange(spec.cut.normal);
    spec.cut = cutAt(spec.cut.normal, lo + (hi - lo) * e.target.value / 1000, spec.cut);
    renderer.clippingPlanes = cutPlanes(spec.cut); applyCut(true); $('cutread').textContent = cutText(spec.cut); saveLink();
  };
  $('cutpos').onchange = () => { if (spec.cut) refreshCaps(); };
  $('cutflip').onclick = () => { if (spec.cut) setCut({ ...spec.cut, flip: !spec.cut.flip }); };
  $('cutslice').onchange = (e) => { if (spec.cut) setCut({ ...spec.cut, thickness: parseFloat(e.target.value) / 1000 }); };
  $('cutoff').onclick = () => { setCut(null); measure.on = false; showMeasure(); };
  $('cutmeasure').onclick = () => { measure.on = !measure.on; if (!measure.on) measure.points = []; showMeasure(); };
  $('cutlook').onclick = () => {
    if (!spec.cut) return;
    // A flat view straight at the cut face, for measuring: the eye is on the side that was cut away.
    const plane = cutPlanes(spec.cut)[0], n = plane.normal, { u, v } = planeAxes(n), box = reply.packs.new;
    let lu = Infinity, hu = -Infinity, lv = Infinity, hv = -Infinity; const c = new THREE.Vector3();
    for (const x of [box.box_min[0], box.box_max[0]]) for (const y of [box.box_min[1], box.box_max[1]]) for (const z of [box.box_min[2], box.box_max[2]]) { c.set(x, y, z); lu = Math.min(lu, c.dot(u)); hu = Math.max(hu, c.dot(u)); lv = Math.min(lv, c.dot(v)); hv = Math.max(hv, c.dot(v)); }
    const origin = n.clone().multiplyScalar(-plane.constant), centre = origin.addScaledVector(u, (lu + hu) / 2).addScaledVector(v, (lv + hv) / 2);
    const size = paneSize(), free = inset(), room = [Math.max(50, size[0] - free[1] - free[3]), Math.max(50, size[1] - free[0] - free[2])];
    const perPixel = Math.max((hu - lu) / room[0], (hv - lv) / room[1]) / 0.85;
    // Move the centre so that the cut sits in the room that the bars leave free.
    centre.addScaledVector(u, (free[1] - free[3]) / 2 * perPixel).addScaledVector(v, (free[2] - free[0]) / 2 * -perPixel);
    const reach = Math.round((new THREE.Vector3(...box.box_min).distanceTo(new THREE.Vector3(...box.box_max)) + 3) * 1000) / 1000;
    const s = currentSpec(); nav.push();
    s.camera = { type: 'orthographic', centre: centre.toArray().map((x) => Math.round(x * 1e5) / 1e5), direction: n.toArray(), up: v.toArray(), mm_per_px: Math.round(perPixel * 1e7) / 1e4, near: -reach, far: reach };
    open(s).then(() => setMode('orbit'));
  };
  const hints = { orbit: 'One finger: turn\nTwo fingers: move, pinch: zoom\nDouble tap: new centre', walk: 'Drag: look around\nStick: walk\nTwo fingers: up, down, pinch: forward' };
  const showMode = () => {
    $('mo').classList.toggle('on', nav.mode === 'orbit'); $('mw').classList.toggle('on', nav.mode === 'walk');
    $('pace').style.display = nav.mode === 'walk' ? '' : 'none';
    document.body.classList.toggle('walk', nav.mode === 'walk');
    let seen = {}; try { seen = JSON.parse(localStorage.getItem('viewHints') || '{}'); } catch (e) { seen = {}; }
    if (!seen[nav.mode]) { $('hint').textContent = hints[nav.mode]; $('hint').style.display = 'block'; seen[nav.mode] = 1; try { localStorage.setItem('viewHints', JSON.stringify(seen)); } catch (e) { /* private window */ } }
  };
  setMode = async (mode) => {
    if (mode === 'walk' && camera.isOrthographicCamera) { $('proj').onclick(); await opening; }   // walking needs a perspective eye
    nav.setMode(mode); showMode(); draw();
  };
  $('walk').onclick = () => setMode(nav.mode === 'orbit' ? 'walk' : 'orbit');
  $('pace').onclick = () => { nav.speed = { 0.3: 1, 1: 3, 3: 0.3 }[nav.speed]; $('pace').textContent = { 0.3: 'Slow', 1: 'Normal', 3: 'Fast' }[nav.speed]; };
  $('home').onclick = () => { nav.push(); const s = currentSpec(); s.camera = JSON.parse(JSON.stringify(homeCamera)); if (s.camera.inset) s.camera.inset = inset(); open(s); };
  $('back').onclick = () => { nav.back(); };
  // Quick places. Each is a full view: model, part, camera and mode.
  const go = (model, part, cam, mode) => {
    nav.push(); const s = currentSpec();
    for (const side of [s.new, s.old]) if (side) { side.model = model; side.part = part; }
    s.camera = cam; s.hide = []; s.isolate = [];
    $('sheet').classList.remove('open');
    open(s).then(() => setMode(mode));
  };
  const places = {
    'Front': () => go(spec.new.model, 'all', fitCamera('front', 'perspective', 'part'), 'orbit'),
    'Above': () => go(spec.new.model, 'all', fitCamera('top', 'orthographic', 'part'), 'orbit'),
  };
  $('places').innerHTML = Object.keys(places).map((k) => `<button data-place="${k}">${k}</button>`).join('');
  document.querySelectorAll('[data-place]').forEach((b) => { b.onclick = places[b.dataset.place]; });
  showMode();
}

// What is under a page point: the side that is drawn there, and the first surface the ray meets.
const ray = new THREE.Raycaster();
let picked = null;
function hitAt(clientX, clientY) {
  if (!spec) return null;
  const rect = canvas.getBoundingClientRect(); let u = (clientX - rect.left) / rect.width; const v = (clientY - rect.top) / rect.height;
  let side = sides.new;
  if (spec.layout === 'old' || (spec.layout === 'wipe' && u < spec.split)) side = sides.old;
  if (spec.layout === 'pair') { if (u < 0.5) side = sides.old; u = (u % 0.5) * 2; }
  if (!side.root) side = sides.new;
  if (!side.root) return null;
  ray.setFromCamera(new THREE.Vector2(u * 2 - 1, 1 - v * 2), camera);
  const targets = side.meshes.filter((m) => { let o = m; while (o) { if (!o.visible) return false; o = o.parent; } return true; });
  for (const group of side.caps || []) group.traverse((o) => { if (o.isMesh) targets.push(o); });
  // What the cut took away cannot be touched; a cut face can.
  const planes = renderer.clippingPlanes || [];
  const hit = ray.intersectObjects(targets, false).find((h) => h.object.userData.cap || planes.every((pl) => pl.distanceToPoint(h.point) >= -1e-6));
  return hit ? { hit, side, pane: { left: rect.left + (spec.layout === 'pair' ? (side === sides.old ? 0 : rect.width / 2) : 0), width: spec.layout === 'pair' ? rect.width / 2 : rect.width, top: rect.top, height: rect.height } } : null;
}
function paneOf(clientX) {
  const rect = canvas.getBoundingClientRect(); const u = (clientX - rect.left) / rect.width;
  let side = sides.new;
  if (spec.layout === 'old' || (spec.layout === 'wipe' && u < spec.split)) side = sides.old;
  if (spec.layout === 'pair' && u < 0.5) side = sides.old;
  if (!side.root) side = sides.new;
  const half = spec.layout === 'pair';
  return { side, left: rect.left + (half && side === sides.new && sides.old.root ? rect.width / 2 : 0), width: half ? rect.width / 2 : rect.width, top: rect.top, height: rect.height };
}
// Tap a part: name, material, triangles, place in drawing inches.
function showPart(clientX, clientY) {
  const found = hitAt(clientX, clientY);
  if (!found) { $('pick').classList.remove('open'); return; }
  const m = found.hit.object, p = found.hit.point;
  const { name, triangles: tris } = m.userData.cap ? { name: m.userData.name, triangles: 0 } : found.side.nodeAt(found.hit);
  const station = positionText(p);
  picked = { name, text: `${name}\n${m.userData.cap ? 'cut face' : `material ${m.userData.material.name || 'no name'}\n${tris.toLocaleString()} triangles`}\n${station}` };
  $('picktext').innerHTML = picked.text.split('\n').map((line, i) => (i ? `<div>${line.replace(/</g, '&lt;')}</div>` : `<b>${line.replace(/</g, '&lt;')}</b>`)).join('');
  $('pick').classList.add('open');
}
// ---------- Section cut ----------
const STA = p => info.frame ? [(info.frame.sta_zero_z - p.z) / 0.0254, p.x / 0.0254, (p.y - info.frame.wl_zero_y) / 0.0254] : null;
const positionText = p => info.frame ? STA(p).map((v,i) => ['STA','BL','WL'][i] + ' ' + v.toFixed(1)).join(' ') + ' in' :
  'XYZ ' + p.toArray().map(v => v.toFixed(4)).join(' ') + ' m';
let capTimer = 0;
function capName(side) {
  return (mesh, tri) => {
    if (mesh.userData.neighbour && spec.neighbours !== 'shown') return null;
    if (mesh.userData.piece) return mesh.userData.names[mesh.userData.shownIds[tri]];
    let named = mesh; while (named && !(named.userData.name || named.name)) named = named.parent;
    return named ? (named.userData.name || named.name) : 'no name';
  };
}
function refreshCaps() {
  clearTimeout(capTimer);
  const planes = cutPlanes(spec && spec.cut);
  for (const side of [sides.new, sides.old]) {
    for (const group of side.caps || []) disposeCaps(group);
    side.caps = []; side.cutInfo = [];
    if (!side.root || !planes.length) continue;
    side.scene.updateMatrixWorld(true);
    for (const plane of planes) {
      const made = buildCaps(side.meshes, plane, capName(side));
      side.scene.add(made.group); side.caps.push(made.group); side.cutInfo.push(made);
    }
  }
  showCut();
  draw();
}
function applyCut(later) {
  renderer.clippingPlanes = cutPlanes(spec && spec.cut);
  if (later) { clearTimeout(capTimer); capTimer = setTimeout(refreshCaps, 140); for (const side of [sides.new, sides.old]) for (const group of side.caps || []) group.visible = false; draw(); } else refreshCaps();
}
// The reach of the model along the cut's normal, metres from the origin.
function cutRange(normal) {
  const box = reply.packs.new, n = new THREE.Vector3(...normal); let lo = Infinity, hi = -Infinity;
  for (const x of [box.box_min[0], box.box_max[0]]) for (const y of [box.box_min[1], box.box_max[1]]) for (const z of [box.box_min[2], box.box_max[2]]) { const d = n.x * x + n.y * y + n.z * z; lo = Math.min(lo, d); hi = Math.max(hi, d); }
  return [lo, hi];
}
function cutAt(normal, offset, keep) {
  const box = reply.packs.new, n = new THREE.Vector3(...normal).normalize();
  const mid = new THREE.Vector3(...box.box_min).add(new THREE.Vector3(...box.box_max)).multiplyScalar(0.5);
  const point = mid.addScaledVector(n, offset - n.dot(mid));
  const r6 = (x) => Math.round(x * 1e6) / 1e6;
  return { normal: n.toArray().map((x) => Math.round(x * 1e9) / 1e9), point: point.toArray().map(r6), flip: keep ? keep.flip : false, thickness: keep ? keep.thickness : 0 };
}
function cutText(cut) {
  const n = cut.normal, p = new THREE.Vector3(...cut.point), s = STA(p), mm = (inch) => `${inch.toFixed(1)} in (${(inch * 25.4).toFixed(0)} mm)`;
  let where;
  if (!s) where = positionText(p);
  else if (Math.abs(n[2]) > 0.9999) where = `Station ${mm(s[0])}`;
  else if (Math.abs(n[0]) > 0.9999) where = `Butt line ${mm(s[1])}${Math.abs(s[1]) < 0.05 ? '' : s[1] > 0 ? ' left' : ' right'}`;
  else if (Math.abs(n[1]) > 0.9999) where = `Water line ${mm(s[2])}`;
  else where = `Plane through STA ${s[0].toFixed(1)} BL ${s[1].toFixed(1)} WL ${s[2].toFixed(1)} in`;
  return where + (cut.thickness ? ` · slice ${(cut.thickness * 1000).toFixed(1)} mm` : '');
}
function showCut() {
  const cut = spec && spec.cut;
  $('cut').classList.toggle('on', !!cut);
  document.querySelectorAll('[data-cut]').forEach((b) => b.classList.toggle('on', !!cut && { sta: Math.abs(cut.normal[2]) > 0.9999, bl: Math.abs(cut.normal[0]) > 0.9999, wl: Math.abs(cut.normal[1]) > 0.9999 }[b.dataset.cut] === true));
  if (!cut) { $('cutread').textContent = 'Choose a direction, or tap a point.'; return; }
  const [lo, hi] = cutRange(cut.normal), at = new THREE.Vector3(...cut.normal).dot(new THREE.Vector3(...cut.point));
  if (document.activeElement !== $('cutpos')) $('cutpos').value = Math.round((at - lo) / Math.max(1e-9, hi - lo) * 1000);
  $('cutslice').value = String(Math.round(cut.thickness * 1e4) / 10);
  const info = (sides.new.cutInfo || [])[0];
  const open = info ? info.parts.filter((x) => x.open).length : 0, filled = info ? info.parts.filter((x) => x.closed).length : 0;
  $('cutread').textContent = cutText(cut) + (info ? `\n${filled} part${filled === 1 ? '' : 's'} filled` + (open ? ` · ${open} open shell${open > 1 ? 's' : ''}: edge line only, not filled` : '') : '');
}
function setCut(cut, later) { spec.cut = cut; applyCut(later); saveLink(); measure.points = []; showMeasure(); }

// ---------- Measure between two points ----------
const measure = { on: false, points: [], pane: null };
function planePoint(clientX, clientY, pane, plane) {
  ray.setFromCamera(new THREE.Vector2((clientX - pane.left) / pane.width * 2 - 1, 1 - (clientY - pane.top) / pane.height * 2), camera);
  return ray.ray.intersectPlane(plane, new THREE.Vector3());
}
function measureTap(clientX, clientY) {
  const pane = paneOf(clientX), info = (pane.side.cutInfo || [])[0];
  let point = null, snapped = false, square = false;
  if (info) {
    // On a cut: the tap lands in the plane and goes to the nearest edge line within a thumb's reach.
    const plane = renderer.clippingPlanes[0], on = planePoint(clientX, clientY, pane, plane);
    if (on) {
      const o = new THREE.Vector3(...info.basis.origin), u = new THREE.Vector3(...info.basis.u), v = new THREE.Vector3(...info.basis.v), rel = on.clone().sub(o);
      const perPixel = camera.isPerspectiveCamera ? 2 * camera.position.distanceTo(on) * Math.tan(THREE.MathUtils.degToRad(camera.fov) / 2) / pane.height : viewHeight / camera.zoom / pane.height;
      const near = snapToEdges(info.snap, rel.dot(u), rel.dot(v), 16 * perPixel);
      if (near) {
        let at = near;
        const first = measure.points.length === 1 && measure.points[0].snapped ? measure.points[0].point.clone().sub(o) : null;
        if (first) { const foot = squareFoot(info.snap, near[2], first.dot(u), first.dot(v), rel.dot(u), rel.dot(v), 40 * perPixel); if (foot) { at = foot; square = true; } }
        point = o.clone().addScaledVector(u, at[0]).addScaledVector(v, at[1]); snapped = true;
      }
    }
  }
  if (!point) { const found = hitAt(clientX, clientY); if (found) point = found.hit.point.clone(); }
  if (!point) return;
  if (measure.points.length >= 2) measure.points = [];
  measure.points.push({ point, snapped, square }); measure.pane = pane;
  showMeasure();
}
function showMeasure() {
  const pts = measure.points, layer = $('measure');
  layer.style.display = measure.on || pts.length ? 'block' : 'none';
  $('cutmeasure').classList.toggle('on', measure.on);
  if (!pts.length || !measure.pane || !camera) { layer.innerHTML = ''; $('measureread').textContent = measure.on ? 'Tap two points.' : ''; return; }
  const pane = paneOf(measure.pane.left + measure.pane.width / 2);
  const xy = pts.map((q) => { const s = q.point.clone().project(camera); return [pane.left + (s.x + 1) / 2 * pane.width, pane.top + (1 - s.y) / 2 * pane.height]; });
  let html = xy.map((s, i) => `<circle cx="${s[0]}" cy="${s[1]}" r="6" fill="${pts[i].snapped ? '#ffd23f' : '#fff'}" stroke="#111" stroke-width="2"/>`).join('');
  if (xy.length === 2) html = `<line x1="${xy[0][0]}" y1="${xy[0][1]}" x2="${xy[1][0]}" y2="${xy[1][1]}" stroke="#111" stroke-width="4"/><line x1="${xy[0][0]}" y1="${xy[0][1]}" x2="${xy[1][0]}" y2="${xy[1][1]}" stroke="#ffd23f" stroke-width="2"/>` + html;
  layer.innerHTML = html;
  if (pts.length === 2) {
    const d = pts[0].point.distanceTo(pts[1].point) * 1000;
    measure.mm = d;
    $('measureread').textContent = `${(d / 1000).toFixed(5)} m${pts[1].square ? ' · edge to edge, square to the second edge' : pts.every((q) => q.snapped) ? ' · edge to edge' : ''}`;
  } else $('measureread').textContent = 'Tap the second point.';
}

// ---------- Notes: a pin on a spot, with a few words ----------
// A note is text that somebody typed. It is put on the page with textContent only, never as HTML.
const notes = { list: [], wanting: false, draft: null, kind: 'fault', unsent: [], open: null };
try { notes.unsent = JSON.parse(localStorage.getItem('viewNotesUnsent') || '[]'); } catch (e) { notes.unsent = []; }
const keepUnsent = () => { try { localStorage.setItem('viewNotesUnsent', JSON.stringify(notes.unsent)); } catch (e) { /* private window: they stay until the page is closed */ } };
function noteId() { const b = new Uint8Array(16); crypto.getRandomValues(b); return [...b].map((x) => x.toString(16).padStart(2, '0')).join(''); }
function sameModel(a, b) { return a && b && a.dir === b.dir && a.model === b.model; }
async function loadNotes() {
  if (shotToken || !spec) return;
  try { notes.list = (await api('/api/notes', { new: spec.new })).notes; } catch (e) { return; }      // no connection: the pins on the page stay
  buildPins();
}
function buildPins() {
  const layer = $('pins'); layer.textContent = '';
  const waiting = notes.unsent.filter((u) => spec && sameModel(u.spec.new, spec.new)).map((u) => ({ ...u.note, state: 'waiting', spec: u.spec, answers: [], time: '', waiting: true }));
  notes.pins = [...notes.list, ...waiting].map((n) => {
    const pin = document.createElement('button');
    pin.className = `pin ${n.kind} ${n.state}${n.changed ? ' changed' : ''}`;
    pin.textContent = { fault: '!', question: '?', idea: 'i' }[n.kind] || '·';
    pin.setAttribute('aria-label', `Note, ${n.kind}`);
    pin.onclick = () => showNote(n, true);
    layer.appendChild(pin);
    return { n, pin, at: new THREE.Vector3(...n.point) };
  });
  if (notes.draft) { const pin = document.createElement('div'); pin.className = 'pin draft'; pin.textContent = '+'; layer.appendChild(pin); notes.pins.push({ n: null, pin, at: notes.draft.point }); }
  $('notewait').textContent = notes.unsent.length ? `${notes.unsent.length} note${notes.unsent.length > 1 ? 's wait' : ' waits'} in this browser: no connection. Sent when it is back.` : '';
  $('notewait').style.display = notes.unsent.length ? 'block' : 'none';
  placePins();
}
function placePins() {
  if (!notes.pins || !notes.pins.length || !camera || !spec) return;
  const rect = canvas.getBoundingClientRect(), half = spec.layout === 'pair' && sides.old.root;
  const left = rect.left + (half ? rect.width / 2 : 0), width = half ? rect.width / 2 : rect.width, q = new THREE.Vector3();
  for (const { pin, at } of notes.pins) {
    q.copy(at).project(camera);
    const x = left + (q.x + 1) / 2 * width, y = rect.top + (1 - q.y) / 2 * rect.height;
    const seen = q.z > -1 && q.z < 1 && x > left && x < left + width && y > rect.top + 50 && y < rect.bottom;
    pin.style.display = seen ? 'block' : 'none';
    if (seen) pin.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)`;
  }
}
function showNote(n, fly) {
  notes.open = n;
  const words = { new: 'new', in_work: 'in work', done: 'done', waiting: 'not sent yet' };
  $('nvhead').textContent = `${{ fault: 'Fault', question: 'Question', idea: 'Idea' }[n.kind] || 'Note'} · ${words[n.state] || n.state}${n.time ? ' · ' + n.time.replace('T', ' ').slice(0, 16) + ' UTC' : ''}`;
  $('nvpart').textContent = `${n.node_plain || n.node}${n.station ? ` · STA ${n.station.sta} BL ${n.station.bl} WL ${n.station.wl}` : ''}`;
  $('nvchanged').style.display = n.changed ? 'block' : 'none';
  $('nvtext').textContent = n.text;
  const box = $('nvanswers'); box.textContent = '';
  for (const a of n.answers || []) { const row = document.createElement('div'); row.className = 'answer'; row.textContent = `Answer${a.time ? ' ' + a.time.slice(0, 10) : ''}: ${a.text}`; box.appendChild(row); }
  $('noteview').classList.add('open'); $('notesheet').classList.remove('open'); $('pick').classList.remove('open'); $('cutpanel').classList.remove('open');
  if (fly && n.spec) { nav.push(); open({ ...n.spec, size: undefined }); }
}
function startNote(clientX, clientY) {
  const found = hitAt(clientX, clientY);
  if (!found) { $('notestatus').textContent = 'Tap on a part.'; return; }
  const m = found.hit.object, name = m.userData.cap ? m.userData.name : found.side.nodeAt(found.hit).name;
  notes.wanting = false; $('notebtn').classList.remove('on');
  notes.draft = { point: found.hit.point.clone(), name, spec: currentSpec() };
  $('notepart').textContent = name;
  $('notestatus').textContent = '';
  $('notesheet').classList.add('open'); $('pick').classList.remove('open'); $('noteview').classList.remove('open');
  buildPins();
  $('notetext').focus();
}
async function sendOne(body) {
  // true: stored. false: no connection or the server is busy, keep it. A text: refused for good, with the reason.
  let reply;
  try { reply = await fetch('/api/note', { method: 'POST', body: JSON.stringify(body) }); } catch (e) { return false; }
  if (reply.ok) return true;
  if (reply.status === 429 || reply.status >= 500) return false;
  try { return (await reply.json()).error || `refused (${reply.status})`; } catch (e) { return `refused (${reply.status})`; }
}
async function sendNote() {
  const text = $('notetext').value.trim();
  if (!text || !notes.draft) { $('notestatus').textContent = 'Write a few words first.'; return; }
  const body = { note: { id: noteId(), text, kind: notes.kind, node: notes.draft.name, point: notes.draft.point.toArray().map((v) => Math.round(v * 1e5) / 1e5) }, spec: notes.draft.spec };
  $('notesend').disabled = true; $('notestatus').textContent = 'Sending';
  const result = await sendOne(body);
  $('notesend').disabled = false;
  if (typeof result === 'string') { $('notestatus').textContent = `Not stored: ${result}`; return; }
  if (result === false) { notes.unsent.push(body); keepUnsent(); }
  notes.draft = null; $('notetext').value = ''; $('notesheet').classList.remove('open');
  $('notestatus').textContent = '';
  note(result ? 'Note stored. Thank you.' : 'No connection: the note waits in this browser.');
  buildPins();
  if (result) loadNotes();
}
let flushing = false;
async function flushNotes() {
  if (flushing || !notes.unsent.length) return;
  flushing = true;
  for (const body of [...notes.unsent]) {
    const result = await sendOne(body);
    if (result === false) break;
    notes.unsent = notes.unsent.filter((u) => u !== body); keepUnsent();
    if (typeof result === 'string') note(`A waiting note was refused: ${result}`);
  }
  flushing = false;
  buildPins(); loadNotes();
}

// Distance from the eye to the nearest surface ahead or below, for the walking speed.
function nearestSurface() {
  if (!sides.new.root) return null;
  let best = null;
  const shown = sides.new.meshes.filter((m) => { let o = m; while (o) { if (!o.visible) return false; o = o.parent; } return true; });
  for (const dir of [camera.getWorldDirection(new THREE.Vector3()), new THREE.Vector3(0, -1, 0)]) {
    ray.set(camera.position, dir);
    const hit = ray.intersectObjects(shown, false)[0];
    if (hit && (best === null || hit.distance < best)) best = hit.distance;
  }
  return best;
}
$('pickclose').onclick = () => $('pick').classList.remove('open');
$('pickcopy').onclick = () => navigator.clipboard.writeText(picked.text).catch(() => {});
$('pickhide').onclick = () => { const s = currentSpec(); s.hide.push(picked.name); $('pick').classList.remove('open'); open(s); };
$('pickonly').onclick = () => { const s = currentSpec(); s.isolate = [picked.name]; $('pick').classList.remove('open'); open(s); };

let tapWants = null;     // 'cut': the next tap sets the cutting plane
function onTap(x, y) {
  if (tapWants === 'cut') {
    tapWants = null; $('cuttap').classList.remove('on');
    const found = hitAt(x, y);
    if (!found) return;
    const o = found.hit.object, normal = found.hit.face ? found.hit.face.normal.clone().transformDirection(o.matrixWorld) : camera.getWorldDirection(new THREE.Vector3()).negate();
    if (normal.dot(camera.getWorldDirection(new THREE.Vector3())) > 0) normal.negate();     // keep what lies behind the tapped surface
    const s = currentSpec(); normal.negate();
    spec.cut = { normal: normal.toArray().map((v) => Math.round(v * 1e9) / 1e9), point: found.hit.point.toArray().map((v) => Math.round(v * 1e6) / 1e6), flip: false, thickness: spec.cut ? spec.cut.thickness : 0 };
    const len = Math.hypot(...spec.cut.normal); spec.cut.normal = spec.cut.normal.map((v) => v / len);
    setCut(spec.cut); return s;
  }
  if (notes.wanting) return startNote(x, y);
  if (measure.on) return measureTap(x, y);
  return showPart(x, y);
}
nav = new Nav(canvas, $('stick'), $('dot'), {
  surfaceAt: (x, y) => { const found = hitAt(x, y); return found ? found.hit.point.clone() : null; },
  nearest: nearestSurface, tapped: onTap, viewHeight: () => viewHeight,
  changed: () => { fitDepth(); draw(); saveLink(); if (measure.points.length) showMeasure(); placePins(); },
  touched: () => { $('hint').style.display = 'none'; },
});
addEventListener('resize', resize);
resize();

let first = null;
info = await (window.bootModels || api('/api/models'));
bootTimes.models = Math.round(performance.now());
buildControls();
let badLink = false;
if (location.hash.startsWith('#s=')) { try { first = decodeSpec(location.hash.slice(3)); } catch (e) { badLink = true; } }
if (!first) {
  const side = (m) => ({ dir: m.dir, base: m.base || '', model: m.model, part: 'all', paint: m.paint || info.paint });
  first = { new: side(info.models[0]), old: info.models[1] ? side(info.models[1]) : null, layout: info.models[1] ? 'wipe' : 'new',
    camera: fitCamera('below_front_left', 'perspective', 'part'), texture_edge: innerWidth < 700 ? 512 : 1024 };
}
const fromLink = location.hash.startsWith('#s=');
let loadMs = await open(first, false);
if (!shotToken && !stale && fromLink && !sides.new.root) {
  // A link that this version cannot open (old, cut short, or for a model that is gone): the default view, and a word about it.
  const side = (m) => ({ dir: m.dir, base: m.base || '', model: m.model, part: 'all', paint: m.paint || info.paint });
  $('fault').style.display = 'none';
  loadMs = await open({ new: side(info.models[0]), camera: fitCamera('below_front_left', 'perspective', 'part'), texture_edge: innerWidth < 700 ? 512 : 1024 }, false);
  note('That link does not open here. This is the default view.');
}
if (badLink) note('That link does not open here. This is the default view.');

if (shotToken) {
  if (!sides.new.root) throw new Error('the model did not load');
  await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  drawNow();
  const blob = await new Promise((r) => canvas.toBlob(r, 'image/png'));
  const meta = { spec, packs: reply.packs, warnings: { new: reply.state.new.warnings, old: reply.state.old ? reply.state.old.warnings : [] },
    hidden_nodes: reply.state.new.hidden.length, view_matrix: camera.matrixWorldInverse.toArray(), projection_matrix: camera.projectionMatrix.toArray(),
    cut: spec.cut ? Object.fromEntries(['new', 'old'].filter((k) => sides[k].root).map((k) => [k, (sides[k].cutInfo || []).map((i) => ({ basis: i.basis, parts: i.parts, cut_triangles: i.triangles }))])) : null,
    page_load_ms: loadMs, renderer: renderer.getContext().getParameter(renderer.getContext().VERSION), draw_calls: renderer.info.render.calls };
  await fetch(`/api/shot/${shotToken}/png`, { method: 'POST', body: blob });
  await fetch(`/api/shot/${shotToken}/meta`, { method: 'POST', body: JSON.stringify(meta) });
  document.title = 'shot-done';
} else {
  addEventListener('hashchange', () => { if (location.hash.startsWith('#s=')) open(decodeSpec(location.hash.slice(3))); });
  // File watching: when a model file changes, its pack gets a new id; load it and keep the camera.
  setInterval(async () => {
    if (!shown || document.hidden || busy || polling) return;
    polling = true;
    try {
      const now = await api('/api/packs', { new: spec.new, old: spec.old });
      if (now.new.id !== sides.new.id || (now.old && now.old.id !== sides.old.id)) { open(currentSpec(), true); return; }
      for (const k of ['new', 'old']) {
        // A saved texture: only the pictures are loaded again, shapes and camera stay.
        if (now[k] && sides[k].textureStamp && sides[k].textureStamp !== now[k].textures) sides[k].textures = sides[k].loadTextures(sides[k].id, sides[k].edge, sides[k].token, { more: draw });
        if (now[k]) sides[k].textureStamp = now[k].textures;
      }
    } catch (e) { /* server away: keep the picture */ } finally { polling = false; }
  }, 700);
}
