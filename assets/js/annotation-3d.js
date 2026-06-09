/* ============================================
   TAGCAST — Point cloud 3D annotation (simplified)
   three.js (CDN, lazy) point cloud + 3D cuboid editor.
   Camera: Ctrl+Left rotate · Ctrl+Middle zoom · Ctrl+Right pan
   Box transform: select, press Q/W/E (move/rotate/scale), drag to apply.
   Registers window.WS3D.createRenderer, used by the WS engine.
   ============================================ */
(function () {
  'use strict';
  var el = WS._el;
  var THREE_URL = 'https://cdn.jsdelivr.net/npm/three@0.149.0/build/three.min.js';
  var _loading = null;

  function ensureThree() {
    if (window.THREE) return Promise.resolve();
    if (_loading) return _loading;
    _loading = new Promise(function (resolve, reject) {
      var s = document.createElement('script');
      s.src = THREE_URL;
      s.onload = function () { resolve(); };
      s.onerror = function () { reject(new Error('three.js 加载失败（需联网 CDN）')); };
      document.head.appendChild(s);
    });
    return _loading;
  }

  function createRenderer(mediaEl, methodEl, ctx, isTracking) {
    var labels = ctx.labels && ctx.labels.length ? ctx.labels : [{ name: '目标', color: '#E60012' }];
    var maxT = ctx.config.max_targets || null;
    var active = labels[0];
    var boxes = [];            // {id,label,center:[x,y,z],size:[w,h,d],rot:[x,y,z], keyframes?}
    var sel = -1, nextId = 1, history = [];
    var mode = 'move';         // move|rotate|scale (Q/W/E)
    var frame = 0, NFRAMES = 10;
    var THREE, scene, camera, renderer, meshes = [], axes = null, raf = null;
    var cam = { radius: 18, theta: 0.7, phi: 1.0, target: null };
    var api = {
      getResult: function () { return { type: isTracking ? 'tracking3d' : 'cuboid3d', boxes: serialize() }; },
      setResult: function (d) { if (d && d.boxes) { boxes = d.boxes; nextId = boxes.reduce(function (m, b) { return Math.max(m, b.id || 0); }, 0) + 1; if (scene) rebuild(); renderList(); } },
      undo: function () { if (history.length) { boxes = JSON.parse(history.pop()); sel = -1; if (scene) rebuild(); renderList(); ctx.onChange(); } },
      destroy: function () {
        if (raf) cancelAnimationFrame(raf);
        window.removeEventListener('keydown', onKey);
        // Free the WebGL context so navigating between 3D tasks doesn't exhaust the browser limit.
        if (renderer) { try { renderer.dispose(); renderer.forceContextLoss(); } catch (e) {} if (renderer.domElement && renderer.domElement.parentNode) renderer.domElement.parentNode.removeChild(renderer.domElement); renderer = null; }
      }
    };

    mediaEl.innerHTML = '<div class="text-sm text-secondary" style="padding:30px">正在加载 3D 点云引擎…</div>';
    ensureThree().then(function () { THREE = window.THREE; build(); }).catch(function (e) {
      mediaEl.innerHTML = '<div class="text-sm text-red" style="padding:30px">' + e.message + '</div>';
    });

    function pushHist() { history.push(JSON.stringify(boxes)); if (history.length > 30) history.shift(); }
    function serialize() {
      return boxes.map(function (b) {
        var o = { id: b.id, label: { name: b.label.name, color: b.label.color }, center: b.center, size: b.size, rot: b.rot };
        if (isTracking && b.keyframes) o.keyframes = b.keyframes;
        return o;
      });
    }

    function build() {
      mediaEl.innerHTML = '';
      var bar = el('div', { class: 'ws-mediactl mb-8' });
      bar.appendChild(el('span', { class: 'text-sm', text: 'Ctrl+左/中/右 = 旋转/缩放/平移视角' }));
      var addBtn = el('button', { class: 'ws-tool-btn', text: '＋ 新建包围盒' });
      addBtn.addEventListener('click', addBox);
      bar.appendChild(addBtn);
      ['move:Q 移动', 'rotate:W 旋转', 'scale:E 缩放'].forEach(function (m) {
        var parts = m.split(':'); var b = el('button', { class: 'ws-tool-btn', text: parts[1] }); b.dataset.mode = parts[0];
        b.addEventListener('click', function () { setMode(parts[0]); });
        bar.appendChild(b);
      });
      mediaEl.appendChild(bar);

      var wrap = el('div', { class: 'ws-canvas-wrap', style: 'min-height:440px' });
      mediaEl.appendChild(wrap);

      scene = new THREE.Scene(); scene.background = new THREE.Color(0x0d0d0d);
      var w = wrap.clientWidth || 760, h = 440;
      camera = new THREE.PerspectiveCamera(55, w / h, 0.1, 1000);
      cam.target = new THREE.Vector3(0, 0, 0);
      renderer = new THREE.WebGLRenderer({ antialias: true });
      renderer.setSize(w, h); wrap.appendChild(renderer.domElement);
      scene.add(new THREE.GridHelper(40, 40, 0x333333, 0x222222));
      buildCloud();
      bindCamera(renderer.domElement);
      window.addEventListener('keydown', onKey);
      if (isTracking) buildTimeline();
      updateCamera(); rebuild(); animate();

      // tools in method pane
      buildPalette();
      methodEl.appendChild(el('div', { class: 'ws-field-label', text: '包围盒列表' }));
      methodEl.appendChild(listWrap);
      var ctlRow = el('div', { class: 'flex gap-8 mt-8' });
      var copyB = el('button', { class: 'btn btn-sm btn-secondary', text: '复制选中' });
      copyB.addEventListener('click', copyBox);
      var clrB = el('button', { class: 'btn btn-sm btn-ghost danger', text: '清空全部' });
      clrB.addEventListener('click', function () { if (!boxes.length) return; confirmAction('清空全部包围盒？', function () { pushHist(); boxes = []; sel = -1; rebuild(); renderList(); ctx.onChange(); }); });
      ctlRow.appendChild(copyB); ctlRow.appendChild(clrB);
      methodEl.appendChild(ctlRow);
      methodEl.appendChild(el('div', { class: 'form-hint mt-8', text: '选中包围盒后按 Q/W/E 切换移动/旋转/缩放，再用左键拖拽调整。' }));
      renderList();
    }

    function buildCloud() {
      // Synthetic point cloud: ground scatter + a few object-shaped clusters.
      var pts = [], colors = [];
      for (var i = 0; i < 6000; i++) {
        var x = (Math.random() - 0.5) * 36, z = (Math.random() - 0.5) * 36;
        var y = -2 + Math.random() * 0.3;
        pts.push(x, y, z); colors.push(0.3, 0.35, 0.4);
      }
      [[6, -1, 4], [-7, -1, -3], [0, -1, -8]].forEach(function (c) {
        for (var j = 0; j < 1200; j++) {
          pts.push(c[0] + (Math.random() - 0.5) * 3, c[1] + Math.random() * 3, c[2] + (Math.random() - 0.5) * 2);
          colors.push(0.6, 0.7, 0.9);
        }
      });
      var g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3));
      g.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
      scene.add(new THREE.Points(g, new THREE.PointsMaterial({ size: 0.08, vertexColors: true })));
    }

    function hexToNum(h) { return parseInt((h || '#E60012').replace('#', '0x')); }

    function rebuild() {
      meshes.forEach(function (m) { scene.remove(m); });
      meshes = [];
      if (axes) { scene.remove(axes); axes = null; }
      boxes.forEach(function (b, i) {
        var c = boxAt(b);
        var geo = new THREE.BoxGeometry(c.size[0], c.size[1], c.size[2]);
        var edges = new THREE.LineSegments(new THREE.EdgesGeometry(geo), new THREE.LineBasicMaterial({ color: hexToNum(b.label.color), linewidth: 2 }));
        var fill = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: hexToNum(b.label.color), transparent: true, opacity: i === sel ? 0.22 : 0.1 }));
        var grp = new THREE.Group(); grp.add(fill); grp.add(edges);
        grp.position.set(c.center[0], c.center[1], c.center[2]);
        grp.rotation.set(c.rot[0], c.rot[1], c.rot[2]);
        grp.userData.idx = i;
        scene.add(grp); meshes.push(grp);
        if (i === sel) { axes = new THREE.AxesHelper(Math.max.apply(null, c.size)); axes.position.copy(grp.position); scene.add(axes); }
      });
    }
    function boxAt(b) {
      if (!isTracking || !b.keyframes) return b;
      var ks = Object.keys(b.keyframes).map(Number).sort(function (a, c) { return a - c; });
      if (!ks.length) return b;
      if (frame <= ks[0]) return mix(b, b.keyframes[ks[0]]);
      if (frame >= ks[ks.length - 1]) return mix(b, b.keyframes[ks[ks.length - 1]]);
      for (var i = 0; i < ks.length - 1; i++) if (frame >= ks[i] && frame <= ks[i + 1]) {
        var a = b.keyframes[ks[i]], c2 = b.keyframes[ks[i + 1]], f = (frame - ks[i]) / (ks[i + 1] - ks[i]);
        return mix(b, { center: lerp3(a.center, c2.center, f), size: a.size, rot: a.rot });
      }
      return b;
    }
    function mix(b, kf) { return { center: kf.center, size: kf.size || b.size, rot: kf.rot || b.rot, label: b.label, id: b.id }; }
    function lerp3(a, b, f) { return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f]; }

    function addBox() {
      if (maxT && boxes.length >= maxT) { showToast('已达单帧上限 ' + maxT, 'error'); return; }
      pushHist();
      var b = { id: nextId++, label: active, center: [0, 0, 0], size: [3, 2, 2], rot: [0, 0, 0] };
      if (isTracking) { b.keyframes = {}; b.keyframes[frame] = { center: [0, 0, 0], size: [3, 2, 2], rot: [0, 0, 0] }; }
      boxes.push(b); sel = boxes.length - 1; rebuild(); renderList(); ctx.onChange();
    }
    function copyBox() {
      if (sel < 0) return; if (maxT && boxes.length >= maxT) { showToast('已达上限', 'error'); return; }
      pushHist(); var c = JSON.parse(JSON.stringify(boxes[sel])); c.id = nextId++; c.center = [c.center[0] + 2, c.center[1], c.center[2]];
      boxes.push(c); sel = boxes.length - 1; rebuild(); renderList(); ctx.onChange();
    }
    function setMode(m) { mode = m; document.querySelectorAll('.ws-mediactl .ws-tool-btn').forEach(function (b) { if (b.dataset.mode) b.classList.toggle('active', b.dataset.mode === m); }); }

    function onKey(e) {
      if (document.activeElement.tagName === 'INPUT' || document.activeElement.tagName === 'TEXTAREA') return;
      if (e.key === 'q' || e.key === 'Q') setMode('move');
      else if (e.key === 'w' || e.key === 'W') setMode('rotate');
      else if (e.key === 'e' || e.key === 'E') setMode('scale');
      else if ((e.key === 'Delete' || e.key === 'Backspace') && sel >= 0) { pushHist(); boxes.splice(sel, 1); sel = -1; rebuild(); renderList(); ctx.onChange(); }
    }

    /* camera + box drag */
    function bindCamera(dom) {
      var down = false, btn = 0, lx = 0, ly = 0, ctrl = false;
      dom.addEventListener('contextmenu', function (e) { e.preventDefault(); });
      dom.addEventListener('mousedown', function (e) {
        down = true; btn = e.button; lx = e.clientX; ly = e.clientY; ctrl = e.ctrlKey || e.metaKey;
        if (!ctrl && e.button === 0) { var hit = pick(e); if (hit >= 0) { sel = hit; rebuild(); renderList(); } }
      });
      window.addEventListener('mousemove', function (e) {
        if (!down) return;
        var dx = e.clientX - lx, dy = e.clientY - ly; lx = e.clientX; ly = e.clientY;
        if (ctrl) {
          if (btn === 0) { cam.theta -= dx * 0.005; cam.phi = Math.max(0.1, Math.min(3.0, cam.phi - dy * 0.005)); }
          else if (btn === 1) { cam.radius = Math.max(3, cam.radius * (1 + dy * 0.01)); }
          else if (btn === 2) { panCamera(dx, dy); }
          updateCamera();
        } else if (btn === 0 && sel >= 0) { transformBox(dx, dy); }
      });
      window.addEventListener('mouseup', function () { if (down && !ctrl && sel >= 0) ctx.onChange(); down = false; });
      dom.addEventListener('wheel', function (e) { e.preventDefault(); cam.radius = Math.max(3, cam.radius * (1 + (e.deltaY > 0 ? 0.1 : -0.1))); updateCamera(); });
    }
    function pick(e) {
      var r = renderer.domElement.getBoundingClientRect();
      var m = new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
      var rc = new THREE.Raycaster(); rc.setFromCamera(m, camera);
      var hits = rc.intersectObjects(meshes, true);
      if (hits.length) { var o = hits[0].object; while (o && o.userData.idx == null) o = o.parent; return o ? o.userData.idx : -1; }
      return -1;
    }
    function curRef() { var b = boxes[sel]; if (isTracking) { if (!b.keyframes[frame]) b.keyframes[frame] = { center: b.center.slice(), size: b.size.slice(), rot: b.rot.slice() }; return b.keyframes[frame]; } return b; }
    function transformBox(dx, dy) {
      var b = curRef();
      if (mode === 'move') { b.center[0] += dx * 0.03; b.center[2] += dy * 0.03; }
      else if (mode === 'rotate') { b.rot[1] += dx * 0.02; }
      else if (mode === 'scale') { b.size[0] = Math.max(0.3, b.size[0] + dx * 0.03); b.size[2] = Math.max(0.3, b.size[2] + dx * 0.03); b.size[1] = Math.max(0.3, b.size[1] - dy * 0.03); }
      rebuild();
    }
    function panCamera(dx, dy) {
      var right = new THREE.Vector3().subVectors(camera.position, cam.target).cross(new THREE.Vector3(0, 1, 0)).normalize();
      var up = new THREE.Vector3(0, 1, 0);
      cam.target.addScaledVector(right, -dx * 0.02); cam.target.addScaledVector(up, dy * 0.02);
    }
    function updateCamera() {
      var x = cam.target.x + cam.radius * Math.sin(cam.phi) * Math.cos(cam.theta);
      var y = cam.target.y + cam.radius * Math.cos(cam.phi);
      var z = cam.target.z + cam.radius * Math.sin(cam.phi) * Math.sin(cam.theta);
      camera.position.set(x, y, z); camera.lookAt(cam.target);
    }
    function animate() { raf = requestAnimationFrame(animate); renderer.render(scene, camera); }

    /* palette + list */
    var listWrap = el('div', { id: 'cuboid-list' });
    function buildPalette() {
      methodEl.appendChild(el('div', { class: 'ws-field-label', text: '类别' }));
      var pal = el('div', { class: 'mb-12' });
      labels.forEach(function (lb) {
        var tag = el('span', { class: 'ws-label-tag' });
        tag.appendChild(el('span', { class: 'ws-label-dot', style: 'background:' + (lb.color || '#666') }));
        tag.appendChild(document.createTextNode(lb.name));
        tag.dataset.name = lb.name;
        tag.addEventListener('click', function () { active = lb; syncPal(pal); });
        pal.appendChild(tag);
      });
      methodEl.appendChild(pal); syncPal(pal);
    }
    function syncPal(pal) { pal.querySelectorAll('.ws-label-tag').forEach(function (t) { var on = active && t.dataset.name === active.name; t.classList.toggle('selected', on); var lb = labels.filter(function (x) { return x.name === t.dataset.name; })[0]; t.style.background = on ? lb.color : ''; t.style.borderColor = on ? lb.color : ''; }); }
    function renderList() {
      listWrap.innerHTML = '';
      if (!boxes.length) { listWrap.appendChild(el('div', { class: 'text-sm text-secondary', text: '暂无包围盒' })); return; }
      boxes.forEach(function (b, i) {
        var row = el('div', { class: 'ws-anno-item' + (i === sel ? ' selected' : '') });
        row.appendChild(el('span', { class: 'ws-label-dot', style: 'background:' + (b.label.color || '#666') }));
        row.appendChild(el('span', { style: 'flex:1', text: b.label.name + ' #' + b.id + (isTracking ? ' · ' + Object.keys(b.keyframes || {}).length + '关键帧' : '') }));
        var del = el('button', { class: 'btn btn-sm btn-ghost danger', text: '删除' });
        del.addEventListener('click', function () { pushHist(); boxes.splice(i, 1); sel = -1; rebuild(); renderList(); ctx.onChange(); });
        row.appendChild(del);
        row.addEventListener('click', function (e) { if (e.target === del) return; sel = i; rebuild(); renderList(); });
        listWrap.appendChild(row);
      });
    }

    function buildTimeline() {
      var tl = el('div', { class: 'mt-8' });
      tl.appendChild(el('div', { class: 'ws-field-label', text: '时序帧（拖动打关键帧）' }));
      var slider = el('input', { type: 'range', min: '0', max: String(NFRAMES - 1), value: '0', style: 'width:100%' });
      var lbl = el('span', { class: 'text-xs text-secondary', text: '帧 0 / ' + (NFRAMES - 1) });
      slider.addEventListener('input', function () { frame = parseInt(slider.value); lbl.textContent = '帧 ' + frame + ' / ' + (NFRAMES - 1); rebuild(); });
      var keyBtn = el('button', { class: 'btn btn-sm btn-secondary mt-8', text: '在当前帧打关键帧' });
      keyBtn.addEventListener('click', function () { if (sel < 0) return showToast('请先选目标', 'info'); var c = boxAt(boxes[sel]); boxes[sel].keyframes[frame] = { center: c.center.slice(), size: c.size.slice(), rot: c.rot.slice() }; renderList(); showToast('关键帧 @帧' + frame, 'success', 1000); ctx.onChange(); });
      tl.appendChild(slider); tl.appendChild(lbl); tl.appendChild(keyBtn);
      mediaEl.appendChild(tl);
    }

    return api;
  }

  window.WS3D = { createRenderer: createRenderer };
  WS.setPointCloudRenderer(function (mediaEl, methodEl, ctx, isTracking) { return createRenderer(mediaEl, methodEl, ctx, isTracking); });
})();
