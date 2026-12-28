// Moving the camera with fingers, mouse and keys. Two modes: ORBIT turns round a point, WALK keeps the eye and
// turns the head. Every gesture starts from a fresh snapshot whenever the number of fingers changes, so a finger
// that comes late or leaves early never makes the picture jump.
import * as THREE from 'three';

const Y = new THREE.Vector3(0, 1, 0);
const LIMIT = Math.PI / 2 - 0.002;

export class Nav {
  // hooks: surfaceAt(x, y) -> Vector3 or null (page pixels), changed(), viewHeight() / setViewHeight(m) for an orthographic camera
  constructor(element, stick, dot, hooks) {
    this.element = element; this.stick = stick; this.dot = dot; this.hooks = hooks;
    this.camera = null; this.target = new THREE.Vector3(); this.mode = 'orbit'; this.speed = 1;
    this.pointers = new Map(); this.start = null; this.keys = new Set(); this.move = new THREE.Vector2(); this.stickId = null;
    this.history = []; this.lastTap = null; this.near = 2; this.glide = null; this.clock = 0;
    element.addEventListener('pointerdown', (e) => this.down(e));
    element.addEventListener('pointermove', (e) => this.moved(e));
    for (const type of ['pointerup', 'pointercancel', 'lostpointercapture']) element.addEventListener(type, (e) => this.up(e));
    element.addEventListener('wheel', (e) => this.wheel(e), { passive: false });
    element.addEventListener('contextmenu', (e) => e.preventDefault());
    for (const type of ['touchstart', 'touchmove', 'gesturestart']) element.addEventListener(type, (e) => e.preventDefault(), { passive: false });
    stick.addEventListener('pointerdown', (e) => { this.stickId = e.pointerId; stick.setPointerCapture(e.pointerId); this.stickMove(e); e.preventDefault(); });
    stick.addEventListener('pointermove', (e) => { if (e.pointerId === this.stickId) this.stickMove(e); });
    for (const type of ['pointerup', 'pointercancel']) stick.addEventListener(type, (e) => { if (e.pointerId === this.stickId) { this.stickId = null; this.move.set(0, 0); stick.firstElementChild.style.transform = ''; } });
    for (const type of ['touchstart', 'touchmove']) stick.addEventListener(type, (e) => e.preventDefault(), { passive: false });
    addEventListener('keydown', (e) => { if (e.target.tagName === 'TEXTAREA' || e.target.tagName === 'INPUT' || e.target.tagName === 'SELECT') return; this.keys.add(e.code); if (e.code === 'Escape') { this.keys.clear(); this.pointers.clear(); this.start = null; } });
    addEventListener('keyup', (e) => this.keys.delete(e.code));
    addEventListener('blur', () => { this.keys.clear(); this.pointers.clear(); this.start = null; this.move.set(0, 0); });
    const tick = (now) => { this.frame(now); requestAnimationFrame(tick); };
    requestAnimationFrame(tick);
  }

  attach(camera, target) { this.camera = camera; this.target.copy(target); this.start = null; this.glide = null; }

  // Heading and pitch of the view. A camera that looks straight down or up takes its heading from its screen-up.
  angles() {
    const dir = this.camera.getWorldDirection(new THREE.Vector3());
    const pitch = Math.asin(THREE.MathUtils.clamp(dir.y, -1, 1));
    if (Math.abs(dir.y) > 0.99999) {
      const u = new THREE.Vector3().setFromMatrixColumn(this.camera.matrixWorld, 1);
      return { yaw: dir.y < 0 ? Math.atan2(-u.x, -u.z) : Math.atan2(u.x, u.z), pitch: THREE.MathUtils.clamp(pitch, -LIMIT, LIMIT) };
    }
    return { yaw: Math.atan2(-dir.x, -dir.z), pitch: THREE.MathUtils.clamp(pitch, -LIMIT, LIMIT) };
  }
  static direction(yaw, pitch) { return new THREE.Vector3(-Math.sin(yaw) * Math.cos(pitch), Math.sin(pitch), -Math.cos(yaw) * Math.cos(pitch)); }
  place(eye, dir, distance) {
    this.camera.position.copy(eye); this.camera.up.copy(Y);
    this.target.copy(eye).addScaledVector(dir, distance);
    this.camera.lookAt(this.target); this.camera.updateMatrixWorld();
  }
  size() { const r = this.element.getBoundingClientRect(); return r; }
  // Metres that one page pixel covers at the depth of the centre.
  metresPerPixel(distance) {
    const h = this.size().height;
    return this.camera.isPerspectiveCamera ? 2 * distance * Math.tan(THREE.MathUtils.degToRad(this.camera.fov) / 2) / h : this.hooks.viewHeight() / this.camera.zoom / h;
  }

  snapshot() {
    const c = this.camera, points = [...this.pointers.values()];
    const mid = points.reduce((a, p) => a.add(new THREE.Vector2(p.x, p.y)), new THREE.Vector2()).divideScalar(Math.max(1, points.length));
    this.start = { count: points.length, mid, spread: points.length > 1 ? Math.hypot(points[0].x - points[1].x, points[0].y - points[1].y) : 0,
      eye: c.position.clone(), target: this.target.clone(), distance: Math.max(0.01, c.position.distanceTo(this.target)), ...this.angles(),
      right: new THREE.Vector3().setFromMatrixColumn(c.matrixWorld, 0), up: new THREE.Vector3().setFromMatrixColumn(c.matrixWorld, 1),
      zoom: c.zoom, first: points[0] ? { ...points[0] } : null, moved: false };
    this.glide = null;
  }

  down(e) {
    if (!this.camera) return;
    this.element.setPointerCapture(e.pointerId);
    const button = e.pointerType === 'mouse' ? e.button : 0;
    this.pointers.set(e.pointerId, { x: e.clientX, y: e.clientY, button });
    if (this.mode === 'walk' && this.pointers.size === 1) { const d = this.hooks.nearest(); if (d) this.near = d; }
    this.snapshot();
    this.downAt = { x: e.clientX, y: e.clientY, time: e.timeStamp, single: this.pointers.size === 1 };   // event times: a slow frame must not turn a tap into a hold
    if (this.hooks.touched) this.hooks.touched();
  }
  up(e) {
    if (!this.pointers.has(e.pointerId)) return;
    const was = this.pointers.get(e.pointerId);
    this.pointers.delete(e.pointerId);
    const tap = this.downAt && this.downAt.single && this.pointers.size === 0 && Math.hypot(was.x - this.downAt.x, was.y - this.downAt.y) < 8 && e.timeStamp - this.downAt.time < 350;
    if (this.pointers.size) this.snapshot(); else { this.start = null; this.dot.style.display = 'none'; }
    if (tap && e.type === 'pointerup') {
      const now = e.timeStamp;
      // A single tap waits for a possible second one, so that the part sheet does not open under a double tap.
      clearTimeout(this.tapTimer);
      if (this.lastTap && now - this.lastTap.time < 350 && Math.hypot(was.x - this.lastTap.x, was.y - this.lastTap.y) < 30) { this.lastTap = null; this.centreOn(was.x, was.y); }
      else { this.lastTap = { x: was.x, y: was.y, time: now }; this.tapTimer = setTimeout(() => { if (this.hooks.tapped) this.hooks.tapped(was.x, was.y); }, 360); }
    }
    this.hooks.changed();
  }

  moved(e) {
    const p = this.pointers.get(e.pointerId);
    if (!p || !this.start) return;
    p.x = e.clientX; p.y = e.clientY;
    const s = this.start, points = [...this.pointers.values()], rect = this.size();
    if (points.length !== s.count) { this.snapshot(); return; }
    const mid = points.reduce((a, q) => a.add(new THREE.Vector2(q.x, q.y)), new THREE.Vector2()).divideScalar(points.length);
    const dx = mid.x - s.mid.x, dy = mid.y - s.mid.y;
    const moving = points.length > 1 || (s.first && s.first.button > 0);
    if (this.mode === 'orbit') {
      if (!moving) {
        // One finger: turn round the centre. The scene follows the finger.
        const k = 1.2 * Math.PI / rect.height;
        const dir = Nav.direction(s.yaw - dx * k, THREE.MathUtils.clamp(s.pitch - dy * k, -LIMIT, LIMIT));
        this.place(s.target.clone().addScaledVector(dir, -s.distance), dir, s.distance);
        this.showDot();
      } else {
        // Two fingers (or right drag): move the picture, and zoom toward the point between the fingers.
        const scale = points.length > 1 && s.spread > 10 ? THREE.MathUtils.clamp(s.spread / Math.max(10, Math.hypot(points[0].x - points[1].x, points[0].y - points[1].y)), 0.02, 50) : 1;
        this.zoomAbout(s, s.mid.x - rect.left, s.mid.y - rect.top, scale, dx, dy);
      }
    } else if (!moving) {
      // Walk, one finger: turn the head. The picture follows the finger; the eye stays.
      const k = (this.camera.isPerspectiveCamera ? THREE.MathUtils.degToRad(this.camera.fov) : 0.7) / rect.height;
      this.place(s.eye, Nav.direction(s.yaw + dx * k, THREE.MathUtils.clamp(s.pitch + dy * k, -LIMIT, LIMIT)), s.distance);
    } else {
      // Walk, two fingers: up and down raise and lower the eye, a pinch walks forward and back.
      // The picture follows the fingers: fingers down, eye up, by what a pixel covers at the nearest surface.
      const near = THREE.MathUtils.clamp(this.near, 0.25, 40);
      const spread = points.length > 1 ? Math.hypot(points[0].x - points[1].x, points[0].y - points[1].y) - s.spread : 0;
      const dir = Nav.direction(s.yaw, s.pitch);
      this.place(s.eye.clone().addScaledVector(Y, dy * this.metresPerPixel(near)).addScaledVector(dir, spread * near / 150 * this.speed), dir, s.distance);
    }
    this.hooks.changed();
  }

  // Scale the view about the page point (px, py) of the snapshot, then shift it by (dx, dy) pixels.
  zoomAbout(s, px, py, scale, dx, dy) {
    const rect = this.size(), c = this.camera;
    const mpp0 = c.isPerspectiveCamera ? 2 * s.distance * Math.tan(THREE.MathUtils.degToRad(c.fov) / 2) / rect.height : this.hooks.viewHeight() / s.zoom / rect.height;
    const pivot = s.target.clone().addScaledVector(s.right, (px - rect.width / 2) * mpp0).addScaledVector(s.up, -(py - rect.height / 2) * mpp0);
    const mpp1 = mpp0 * scale;
    const shift = s.right.clone().multiplyScalar(-dx * mpp1).addScaledVector(s.up, dy * mpp1);
    const target = pivot.clone().add(s.target.clone().sub(pivot).multiplyScalar(scale)).add(shift);
    if (c.isPerspectiveCamera) {
      c.position.copy(pivot).add(s.eye.clone().sub(pivot).multiplyScalar(scale)).add(shift);
    } else {
      c.zoom = s.zoom / scale; c.updateProjectionMatrix();
      c.position.copy(s.eye).add(target).sub(s.target);
    }
    this.target.copy(target); c.updateMatrixWorld();
  }

  wheel(e) {
    if (!this.camera) return;
    e.preventDefault();
    this.snapshot();
    const rect = this.size(), s = this.start;
    if (this.mode === 'orbit') this.zoomAbout(s, e.clientX - rect.left, e.clientY - rect.top, Math.exp(THREE.MathUtils.clamp(e.deltaY, -300, 300) * 0.0015), 0, 0);
    else { const dir = Nav.direction(s.yaw, s.pitch); this.place(s.eye.clone().addScaledVector(dir, -e.deltaY * 0.002 * this.pace()), dir, s.distance); }
    this.start = null;
    this.hooks.changed();
  }

  showDot() {
    const p = this.target.clone().project(this.camera), rect = this.size();
    this.dot.style.display = 'block';
    this.dot.style.left = `${rect.left + (p.x + 1) / 2 * rect.width}px`; this.dot.style.top = `${rect.top + (1 - p.y) / 2 * rect.height}px`;
  }

  // Double tap: the surface under the finger becomes the centre and glides to the middle of the picture.
  centreOn(x, y) {
    const point = this.hooks.surfaceAt(x, y);
    if (!point) return;
    this.push();
    const dir = this.camera.getWorldDirection(new THREE.Vector3());
    const depth = Math.max(0.05, point.clone().sub(this.camera.position).dot(dir));
    this.glideTo(point.clone().addScaledVector(dir, -depth), point);
  }
  glideTo(eye, target, ms = 260) {
    this.glide = { from: this.camera.position.clone(), fromTarget: this.target.clone(), eye: eye.clone(), target: target.clone(), t0: performance.now(), ms };
  }

  stickMove(e) {
    const r = this.stick.getBoundingClientRect(), half = r.width / 2;
    const v = new THREE.Vector2((e.clientX - r.left - half) / half, (e.clientY - r.top - half) / half);
    if (v.length() > 1) v.normalize();
    this.move.copy(v);
    this.stick.firstElementChild.style.transform = `translate(${v.x * half * 0.6}px, ${v.y * half * 0.6}px)`;
  }

  // Metres a second in Walk: it follows the distance to the nearest surface, slow in a bay and quick across the field.
  pace() { return THREE.MathUtils.clamp(this.near, 0.25, 40) * 0.6 * this.speed * (this.keys.has('ShiftLeft') || this.keys.has('ShiftRight') ? 3 : 1); }

  frame(now) {
    const dt = Math.min(0.1, (now - this.clock) / 1000); this.clock = now;
    if (!this.camera) return;
    if (this.glide) {
      const g = this.glide, t = Math.min(1, (now - g.t0) / g.ms), k = t * t * (3 - 2 * t);
      this.camera.position.lerpVectors(g.from, g.eye, k); this.target.lerpVectors(g.fromTarget, g.target, k);
      // A glide that keeps the direction only moves; one that turns looks at its centre.
      const before = g.fromTarget.clone().sub(g.from).normalize(), after = g.target.clone().sub(g.eye).normalize();
      if (before.dot(after) < 0.999999 && this.camera.position.distanceTo(this.target) > 1e-6) { this.camera.up.copy(Y); this.camera.lookAt(this.target); }
      this.camera.updateMatrixWorld();
      if (t >= 1) this.glide = null;
      this.hooks.changed();
      return;
    }
    if (this.mode !== 'walk') return;
    const key = (a, b) => (this.keys.has(a) ? 1 : 0) - (this.keys.has(b) ? 1 : 0);
    const side = this.move.x + key('KeyD', 'KeyA'), ahead = -this.move.y + key('KeyW', 'KeyS'), lift = key('KeyE', 'KeyQ');
    if (!side && !ahead && !lift) return;
    if (now - (this.probed || 0) > 300) { this.probed = now; const d = this.hooks.nearest(); if (d) this.near = d; }
    const { yaw, pitch } = this.angles(), dir = Nav.direction(yaw, pitch), step = this.pace() * dt;
    const right = new THREE.Vector3().setFromMatrixColumn(this.camera.matrixWorld, 0);
    const eye = this.camera.position.clone().addScaledVector(dir, ahead * step).addScaledVector(right, side * step).addScaledVector(Y, lift * step);
    this.place(eye, dir, Math.max(0.01, this.camera.position.distanceTo(this.target)));
    this.hooks.changed();
  }

  // Changing the mode never moves the picture. Orbit takes the surface in the middle of the picture as its centre.
  setMode(mode) {
    if (mode === this.mode || !this.camera) return;
    this.mode = mode; this.start = null; this.pointers.clear(); this.move.set(0, 0);
    if (mode === 'orbit') {
      const rect = this.size(), point = this.hooks.surfaceAt(rect.left + rect.width / 2, rect.top + rect.height / 2);
      if (point) { const dir = this.camera.getWorldDirection(new THREE.Vector3()); this.target.copy(this.camera.position).addScaledVector(dir, Math.max(0.05, point.distanceTo(this.camera.position))); }
    } else { const d = this.hooks.nearest(); if (d) this.near = d; }
    this.stick.style.display = mode === 'walk' ? 'block' : 'none';
  }

  push() {
    this.history.push({ eye: this.camera.position.clone(), target: this.target.clone(), zoom: this.camera.zoom, mode: this.mode });
    if (this.history.length > 30) this.history.shift();
  }
  back() {
    const was = this.history.pop();
    if (!was) return false;
    if (!this.camera.isPerspectiveCamera) { this.camera.zoom = was.zoom; this.camera.updateProjectionMatrix(); }
    this.glideTo(was.eye, was.target);
    return true;
  }
}
