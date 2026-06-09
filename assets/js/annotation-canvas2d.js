/* ============================================
   TAGCAST — 2D canvas annotation renderers
   BoxRenderer  : image bbox / polygon / keypoint / mask
   FrameRenderer: video frame boxes with keyframe interpolation
   Registers itself with the WS engine.
   ============================================ */
(function () {
  'use strict';
  var el = WS._el;

  function buildPalette(methodEl, labels, getActive, setActive) {
    methodEl.appendChild(el('div', { class: 'ws-field-label', text: '选择类别（先选后画）' }));
    var pal = el('div', { class: 'mb-12' });
    if (!labels.length) pal.appendChild(el('div', { class: 'text-sm text-red', text: '未配置标签，请在参数配置设置标签来源' }));
    labels.forEach(function (lb) {
      var tag = el('span', { class: 'ws-label-tag' });
      tag.appendChild(el('span', { class: 'ws-label-dot', style: 'background:' + (lb.color || '#666') }));
      tag.appendChild(document.createTextNode(lb.name));
      tag.dataset.name = lb.name;
      tag.addEventListener('click', function () { setActive(lb); syncPalette(); });
      pal.appendChild(tag);
    });
    methodEl.appendChild(pal);
    function syncPalette() {
      var a = getActive();
      pal.querySelectorAll('.ws-label-tag').forEach(function (t) {
        var on = a && t.dataset.name === a.name;
        t.classList.toggle('selected', on);
        var lb = labels.filter(function (x) { return x.name === t.dataset.name; })[0];
        t.style.background = on && lb ? lb.color : '';
        t.style.borderColor = on && lb ? lb.color : '';
      });
    }
    syncPalette();
    return syncPalette;
  }

  /* ================= BoxRenderer (image) ================= */
  function BoxRenderer(mediaEl, methodEl, ctx) {
    var cfg = ctx.config, labels = ctx.labels;
    var shape = cfg.shape || 'rect';
    var maxT = cfg.max_targets || null;
    var rotatable = cfg.rotatable === 'yes' && shape === 'rect';
    var boxes = [], sel = -1, nextId = 1, history = [];
    var active = labels[0] || { name: '对象', color: '#E60012' };

    var bar = el('div', { class: 'ws-mediactl mb-8' });
    bar.appendChild(el('span', { class: 'text-sm', text: '工具：' + ({ rect: '矩形框', polygon: '多边形', keypoint: '关键点', mask: '分割掩码' }[shape]) }));
    var finishBtn = el('button', { class: 'ws-tool-btn', text: '完成多边形' });
    var copyBtn = el('button', { class: 'ws-tool-btn', text: '复制选中' });
    var clearBtn = el('button', { class: 'ws-tool-btn', text: '清空全部' });
    if (shape === 'polygon' || shape === 'mask') bar.appendChild(finishBtn);
    bar.appendChild(copyBtn); bar.appendChild(clearBtn);
    mediaEl.appendChild(bar);

    var wrap = el('div', { class: 'ws-canvas-wrap' });
    var canvas = el('canvas');
    wrap.appendChild(canvas);
    mediaEl.appendChild(wrap);
    var ctxc = canvas.getContext('2d');
    var W = 760, H = 460;
    var img = new Image();
    var hasImg = false;
    var url = ctx.helpers.mediaUrl(ctx.sample);
    img.onload = function () { hasImg = true; fit(); draw(); };
    img.onerror = function () { hasImg = false; canvas.width = W; canvas.height = H; draw(); };
    if (url) img.src = url; else { canvas.width = W; canvas.height = H; draw(); }

    function fit() {
      var maxW = Math.min(wrap.clientWidth || 760, 900) || 760;
      var ratio = img.naturalHeight / img.naturalWidth;
      W = maxW; H = Math.round(maxW * ratio);
      canvas.width = W; canvas.height = H;
    }

    // method pane: palette + object list
    buildPalette(methodEl, labels, function () { return active; }, function (lb) { active = lb; });
    methodEl.appendChild(el('div', { class: 'ws-field-label', text: '已标注对象' }));
    var listEl = el('div', { id: 'box-list' });
    methodEl.appendChild(listEl);
    var hint = el('div', { class: 'form-hint mt-8', text: shape === 'rect' ? '拖拽生成框；选中后可拖动/拖角缩放；Delete 删除' : (shape === 'keypoint' ? '点击添加关键点' : '依次点击顶点，点「完成多边形」闭合') });
    methodEl.appendChild(hint);

    /* ---- drawing state ---- */
    var drawing = false, start = null, cur = null, tempPoly = null;
    var dragging = false, resizing = false, dragOff = null;

    function pos(e) {
      var r = canvas.getBoundingClientRect();
      return { x: (e.clientX - r.left) * (canvas.width / r.width), y: (e.clientY - r.top) * (canvas.height / r.height) };
    }
    function pushHist() { history.push(JSON.stringify(boxes)); if (history.length > 40) history.shift(); }

    canvas.addEventListener('mousedown', function (e) {
      if (!active) { showToast('请先选择类别', 'error', 1200); return; }
      var p = pos(e);
      if (shape === 'rect') {
        var hit = hitRect(p);
        if (hit >= 0 && !boxes[hit].locked) {
          sel = hit;
          if (handleHit(p, boxes[hit])) { resizing = true; }
          else { dragging = true; dragOff = { x: p.x - boxes[hit].x, y: p.y - boxes[hit].y }; }
          renderList(); draw(); return;
        }
        if (maxT && boxes.length >= maxT) { showToast('已达单图上限 ' + maxT + ' 个', 'error'); return; }
        drawing = true; start = p; cur = p;
      } else if (shape === 'keypoint') {
        if (maxT && boxes.length >= maxT) { showToast('已达上限 ' + maxT, 'error'); return; }
        pushHist();
        boxes.push({ id: nextId++, shape: 'keypoint', points: [[p.x, p.y]], label: active, locked: false });
        sel = boxes.length - 1; renderList(); draw(); ctx.onChange();
      } else { // polygon / mask
        if (!tempPoly) tempPoly = { points: [], label: active };
        tempPoly.points.push([p.x, p.y]); draw();
      }
    });
    // move/up bound to window so a drag continues even if the cursor leaves the canvas
    function onMove(e) {
      if (!drawing && !dragging && !resizing) return;
      var p = pos(e);
      if (drawing) { cur = p; draw(); }
      else if (dragging && sel >= 0) { var b = boxes[sel]; b.x = p.x - dragOff.x; b.y = p.y - dragOff.y; draw(); renderList(); ctx.onChange(); }
      else if (resizing && sel >= 0) { var b2 = boxes[sel]; b2.w = Math.max(8, p.x - b2.x); b2.h = Math.max(8, p.y - b2.y); draw(); ctx.onChange(); }
    }
    function onUp() {
      if (drawing && start && cur) {
        var x = Math.min(start.x, cur.x), y = Math.min(start.y, cur.y), w = Math.abs(cur.x - start.x), h = Math.abs(cur.y - start.y);
        if (w > 6 && h > 6) { pushHist(); boxes.push({ id: nextId++, shape: 'rect', x: x, y: y, w: w, h: h, rot: 0, label: active, locked: false }); sel = boxes.length - 1; renderList(); ctx.onChange(); }
      }
      drawing = false; dragging = false; resizing = false; start = cur = null; draw();
    }
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
    finishBtn.addEventListener('click', function () {
      if (tempPoly && tempPoly.points.length >= 3) {
        if (maxT && boxes.length >= maxT) { showToast('已达上限 ' + maxT, 'error'); tempPoly = null; return; }
        pushHist();
        boxes.push({ id: nextId++, shape: shape, points: tempPoly.points.slice(), label: tempPoly.label, locked: false });
        sel = boxes.length - 1; renderList(); ctx.onChange();
      }
      tempPoly = null; draw();
    });
    copyBtn.addEventListener('click', function () {
      if (sel < 0) return; pushHist();
      var c = JSON.parse(JSON.stringify(boxes[sel])); c.id = nextId++;
      if (c.x != null) { c.x += 16; c.y += 16; }
      if (c.points) c.points = c.points.map(function (pt) { return [pt[0] + 16, pt[1] + 16]; });
      c.locked = false; boxes.push(c); sel = boxes.length - 1; renderList(); draw(); ctx.onChange();
    });
    clearBtn.addEventListener('click', function () {
      if (!boxes.length) return;
      confirmAction('清空当前图所有标注框？', function () { pushHist(); boxes = []; sel = -1; renderList(); draw(); ctx.onChange(); });
    });
    document.addEventListener('keydown', onKey);
    function onKey(e) {
      if (document.activeElement.tagName === 'INPUT' || document.activeElement.tagName === 'TEXTAREA') return;
      if ((e.key === 'Delete' || e.key === 'Backspace') && sel >= 0 && !boxes[sel].locked) { e.preventDefault(); pushHist(); boxes.splice(sel, 1); sel = -1; renderList(); draw(); ctx.onChange(); }
    }

    function hitRect(p) {
      for (var i = boxes.length - 1; i >= 0; i--) { var b = boxes[i]; if (b.shape === 'rect' && p.x >= b.x && p.x <= b.x + b.w && p.y >= b.y && p.y <= b.y + b.h) return i; }
      return -1;
    }
    function handleHit(p, b) { return Math.abs(p.x - (b.x + b.w)) < 10 && Math.abs(p.y - (b.y + b.h)) < 10; }

    function draw() {
      ctxc.clearRect(0, 0, canvas.width, canvas.height);
      if (hasImg) ctxc.drawImage(img, 0, 0, canvas.width, canvas.height);
      else { ctxc.fillStyle = '#222'; ctxc.fillRect(0, 0, canvas.width, canvas.height); ctxc.fillStyle = '#888'; ctxc.font = '14px Inter'; ctxc.textAlign = 'center'; ctxc.fillText('无图片预览（数据集可能无文件）', canvas.width / 2, canvas.height / 2); ctxc.textAlign = 'left'; }
      boxes.forEach(function (b, i) {
        var color = (b.label && b.label.color) || '#E60012';
        ctxc.strokeStyle = color; ctxc.lineWidth = i === sel ? 3 : 2; ctxc.fillStyle = color + '22';
        if (b.shape === 'rect') {
          ctxc.save();
          if (b.rot) { ctxc.translate(b.x + b.w / 2, b.y + b.h / 2); ctxc.rotate(b.rot * Math.PI / 180); ctxc.translate(-(b.x + b.w / 2), -(b.y + b.h / 2)); }
          ctxc.fillRect(b.x, b.y, b.w, b.h); ctxc.strokeRect(b.x, b.y, b.w, b.h);
          ctxc.restore();
          tagLabel(b.x, b.y, (b.label && b.label.name) + ' #' + b.id, color);
          if (i === sel) { ctxc.fillStyle = '#fff'; ctxc.fillRect(b.x + b.w - 4, b.y + b.h - 4, 8, 8); ctxc.strokeRect(b.x + b.w - 4, b.y + b.h - 4, 8, 8); }
        } else if (b.points) {
          ctxc.beginPath();
          b.points.forEach(function (pt, k) { k ? ctxc.lineTo(pt[0], pt[1]) : ctxc.moveTo(pt[0], pt[1]); });
          if (b.shape !== 'keypoint') { ctxc.closePath(); ctxc.fill(); }
          ctxc.stroke();
          b.points.forEach(function (pt) { ctxc.fillStyle = color; ctxc.beginPath(); ctxc.arc(pt[0], pt[1], 4, 0, 7); ctxc.fill(); });
          tagLabel(b.points[0][0], b.points[0][1], (b.label && b.label.name) + ' #' + b.id, color);
        }
      });
      if (drawing && start && cur) { ctxc.strokeStyle = active.color || '#E60012'; ctxc.setLineDash([5, 4]); ctxc.strokeRect(Math.min(start.x, cur.x), Math.min(start.y, cur.y), Math.abs(cur.x - start.x), Math.abs(cur.y - start.y)); ctxc.setLineDash([]); }
      if (tempPoly && tempPoly.points.length) {
        ctxc.strokeStyle = active.color || '#E60012'; ctxc.beginPath();
        tempPoly.points.forEach(function (pt, k) { k ? ctxc.lineTo(pt[0], pt[1]) : ctxc.moveTo(pt[0], pt[1]); });
        ctxc.stroke();
        tempPoly.points.forEach(function (pt) { ctxc.fillStyle = active.color; ctxc.beginPath(); ctxc.arc(pt[0], pt[1], 3, 0, 7); ctxc.fill(); });
      }
    }
    function tagLabel(x, y, text, color) {
      ctxc.font = 'bold 11px Inter'; var tw = ctxc.measureText(text).width + 8;
      ctxc.fillStyle = color; ctxc.fillRect(x, y - 16, tw, 16);
      ctxc.fillStyle = '#fff'; ctxc.fillText(text, x + 4, y - 4);
    }

    function renderList() {
      listEl.innerHTML = '';
      if (!boxes.length) { listEl.appendChild(el('div', { class: 'text-sm text-secondary', text: '暂无对象' })); return; }
      boxes.forEach(function (b, i) {
        var row = el('div', { class: 'ws-anno-item' + (i === sel ? ' selected' : '') + (b.locked ? ' locked' : '') });
        row.appendChild(el('span', { class: 'ws-label-dot', style: 'background:' + ((b.label && b.label.color) || '#666') }));
        row.appendChild(el('span', { style: 'flex:1', text: (b.label && b.label.name) + ' #' + b.id }));
        if (rotatable && b.shape === 'rect') {
          var rot = el('input', { type: 'range', min: '0', max: '359', value: String(b.rot || 0), title: '旋转', style: 'width:60px' });
          rot.addEventListener('input', function () { b.rot = parseInt(rot.value); draw(); ctx.onChange(); });
          row.appendChild(rot);
        }
        var lock = el('button', { class: 'btn btn-sm btn-ghost', text: b.locked ? '🔒' : '🔓' });
        lock.addEventListener('click', function () { b.locked = !b.locked; renderList(); });
        var del = el('button', { class: 'btn btn-sm btn-ghost danger', text: '删除' });
        del.addEventListener('click', function () { if (b.locked) return showToast('已锁定，先解锁', 'info'); pushHist(); boxes.splice(i, 1); sel = -1; renderList(); draw(); ctx.onChange(); });
        row.appendChild(lock); row.appendChild(del);
        row.addEventListener('click', function (e) { if (e.target === lock || e.target === del) return; sel = i; renderList(); draw(); });
        listEl.appendChild(row);
      });
    }
    renderList();

    function norm(b) {
      var o = { id: b.id, shape: b.shape, label: { name: b.label && b.label.name, color: b.label && b.label.color }, locked: b.locked };
      if (b.shape === 'rect') { o.x = b.x / canvas.width; o.y = b.y / canvas.height; o.w = b.w / canvas.width; o.h = b.h / canvas.height; o.rot = b.rot || 0; }
      else o.points = b.points.map(function (p) { return [p[0] / canvas.width, p[1] / canvas.height]; });
      return o;
    }
    function denorm(o) {
      var b = { id: o.id, shape: o.shape, label: o.label || active, locked: !!o.locked };
      if (o.shape === 'rect') { b.x = o.x * canvas.width; b.y = o.y * canvas.height; b.w = o.w * canvas.width; b.h = o.h * canvas.height; b.rot = o.rot || 0; }
      else b.points = (o.points || []).map(function (p) { return [p[0] * canvas.width, p[1] * canvas.height]; });
      return b;
    }

    return {
      getResult: function () { return { type: 'bbox2d', shape: shape, boxes: boxes.map(norm) }; },
      setResult: function (d) {
        if (!d || !d.boxes) return;
        function apply() { boxes = d.boxes.map(denorm); nextId = boxes.reduce(function (m, b) { return Math.max(m, b.id || 0); }, 0) + 1; renderList(); draw(); }
        if (hasImg || !url) apply(); else img.addEventListener('load', apply);
      },
      undo: function () { if (history.length) { boxes = JSON.parse(history.pop()); sel = -1; renderList(); draw(); ctx.onChange(); } },
      destroy: function () { document.removeEventListener('keydown', onKey); window.removeEventListener('mousemove', onMove); window.removeEventListener('mouseup', onUp); }
    };
  }

  /* ================= FrameRenderer (video) ================= */
  function FrameRenderer(mediaEl, methodEl, ctx) {
    var labels = ctx.labels && ctx.labels.length ? ctx.labels : [{ name: '目标', color: '#E60012' }];
    var active = labels[0];
    var tracks = []; // {id,label,keyframes:{t:{x,y,w,h}}}  normalized
    var sel = -1, nextId = 1, history = [];

    var url = ctx.helpers.mediaUrl(ctx.sample);
    var vp = (function () {
      var wrap = el('div', { style: 'position:relative' });
      var video = el('video', { controls: 'controls', class: 'ws-media-img', style: 'background:#000;width:100%' });
      if (url) video.src = url;
      var overlay = el('canvas', { style: 'position:absolute;left:0;top:0' });
      wrap.appendChild(video); wrap.appendChild(overlay);
      return { wrap: wrap, video: video, overlay: overlay };
    })();
    mediaEl.appendChild(vp.wrap);
    var ctl = el('div', { class: 'ws-mediactl mt-8' });
    var keyBtn = el('button', { class: 'ws-tool-btn', text: '⏺ 在当前帧打关键帧' });
    var copyBtn = el('button', { class: 'ws-tool-btn', text: '跨帧复制选中' });
    var clrBtn = el('button', { class: 'ws-tool-btn', text: '清空当前帧' });
    ['0.5', '1', '2'].forEach(function (r) { var b = el('button', { class: 'ws-tool-btn', text: r + 'x' }); b.addEventListener('click', function () { vp.video.playbackRate = parseFloat(r); }); ctl.appendChild(b); });
    ctl.appendChild(keyBtn); ctl.appendChild(copyBtn); ctl.appendChild(clrBtn);
    mediaEl.appendChild(ctl);
    var timeline = el('div', { class: 'ws-timeline' });
    var playhead = el('div', { class: 'ws-playhead' });
    timeline.appendChild(playhead);
    mediaEl.appendChild(timeline);

    var cc = vp.overlay.getContext('2d');
    vp.video.addEventListener('loadedmetadata', sizeOverlay);
    window.addEventListener('resize', sizeOverlay);
    function sizeOverlay() { vp.overlay.width = vp.video.clientWidth; vp.overlay.height = vp.video.clientHeight; draw(); renderTimeline(); }
    vp.video.addEventListener('timeupdate', function () { draw(); var d = vp.video.duration || 1; playhead.style.left = (vp.video.currentTime / d * 100) + '%'; });

    buildPalette(methodEl, labels, function () { return active; }, function (lb) { active = lb; });
    methodEl.appendChild(el('div', { class: 'ws-field-label', text: '目标轨迹' }));
    var listEl = el('div', { id: 'track-list' });
    methodEl.appendChild(listEl);
    methodEl.appendChild(el('div', { class: 'form-hint mt-8', text: '在画面拖拽生成目标框（首帧关键帧）；移动到其它时间再拖动框会自动打关键帧，中间帧线性插值。' }));

    function t() { return Math.round((vp.video.currentTime || 0) * 4) / 4; } // snap to 0.25s
    function pos(e) { var r = vp.overlay.getBoundingClientRect(); return { x: (e.clientX - r.left) / r.width, y: (e.clientY - r.top) / r.height }; }
    function interp(track, time) {
      var ks = Object.keys(track.keyframes).map(parseFloat).sort(function (a, b) { return a - b; });
      if (!ks.length) return null;
      if (time <= ks[0]) return track.keyframes[ks[0]];
      if (time >= ks[ks.length - 1]) return track.keyframes[ks[ks.length - 1]];
      for (var i = 0; i < ks.length - 1; i++) {
        if (time >= ks[i] && time <= ks[i + 1]) {
          var a = track.keyframes[ks[i]], b = track.keyframes[ks[i + 1]], f = (time - ks[i]) / (ks[i + 1] - ks[i]);
          return { x: a.x + (b.x - a.x) * f, y: a.y + (b.y - a.y) * f, w: a.w + (b.w - a.w) * f, h: a.h + (b.h - a.h) * f };
        }
      }
      return track.keyframes[ks[0]];
    }
    function pushHist() { history.push(JSON.stringify(tracks)); if (history.length > 30) history.shift(); }

    var drawing = false, start = null, cur = null, dragging = false, dragOff = null;
    vp.overlay.addEventListener('mousedown', function (e) {
      var p = pos(e);
      // hit existing
      for (var i = tracks.length - 1; i >= 0; i--) {
        var box = interp(tracks[i], t()); if (!box) continue;
        if (p.x >= box.x && p.x <= box.x + box.w && p.y >= box.y && p.y <= box.y + box.h) { sel = i; dragging = true; dragOff = { x: p.x - box.x, y: p.y - box.y }; renderList(); return; }
      }
      drawing = true; start = p; cur = p;
    });
    function onMove(e) {
      if (!drawing && !dragging) return;
      var p = pos(e);
      if (drawing) { cur = p; draw(); }
      else if (dragging && sel >= 0) { var box = interp(tracks[sel], t()); tracks[sel].keyframes[t()] = { x: p.x - dragOff.x, y: p.y - dragOff.y, w: box.w, h: box.h }; draw(); ctx.onChange(); }
    }
    function onUp() {
      if (drawing && start && cur) {
        var x = Math.min(start.x, cur.x), y = Math.min(start.y, cur.y), w = Math.abs(cur.x - start.x), h = Math.abs(cur.y - start.y);
        if (w > 0.01 && h > 0.01) { pushHist(); var tr = { id: nextId++, label: active, keyframes: {} }; tr.keyframes[t()] = { x: x, y: y, w: w, h: h }; tracks.push(tr); sel = tracks.length - 1; renderList(); renderTimeline(); ctx.onChange(); }
      }
      drawing = false; dragging = false; start = cur = null; draw();
    }
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
    keyBtn.addEventListener('click', function () { if (sel < 0) return showToast('请先选目标', 'info'); var box = interp(tracks[sel], t()); if (box) { pushHist(); tracks[sel].keyframes[t()] = { x: box.x, y: box.y, w: box.w, h: box.h }; renderTimeline(); showToast('已打关键帧 @' + t() + 's', 'success', 1000); } });
    copyBtn.addEventListener('click', function () { keyBtn.click(); });
    clrBtn.addEventListener('click', function () { pushHist(); tracks.forEach(function (tr) { delete tr.keyframes[t()]; }); tracks = tracks.filter(function (tr) { return Object.keys(tr.keyframes).length; }); renderList(); renderTimeline(); draw(); ctx.onChange(); });
    timeline.addEventListener('click', function (e) { var r = timeline.getBoundingClientRect(); var f = (e.clientX - r.left) / r.width; vp.video.currentTime = f * (vp.video.duration || 0); });

    function draw() {
      cc.clearRect(0, 0, vp.overlay.width, vp.overlay.height);
      var W = vp.overlay.width, H = vp.overlay.height, time = t();
      tracks.forEach(function (tr, i) {
        var box = interp(tr, time); if (!box) return;
        var color = tr.label.color || '#E60012';
        var isKey = tr.keyframes[time] != null;
        cc.strokeStyle = color; cc.lineWidth = i === sel ? 3 : 2; cc.setLineDash(isKey ? [] : [5, 4]);
        cc.strokeRect(box.x * W, box.y * H, box.w * W, box.h * H); cc.setLineDash([]);
        cc.fillStyle = color; cc.font = 'bold 11px Inter';
        cc.fillText(tr.label.name + ' #' + tr.id + (isKey ? ' ◆' : ''), box.x * W + 2, box.y * H - 4);
      });
      if (drawing && start && cur) { cc.strokeStyle = active.color; cc.setLineDash([5, 4]); cc.strokeRect(Math.min(start.x, cur.x) * W, Math.min(start.y, cur.y) * H, Math.abs(cur.x - start.x) * W, Math.abs(cur.y - start.y) * H); cc.setLineDash([]); }
    }
    function renderTimeline() {
      timeline.querySelectorAll('.ws-keyframe').forEach(function (k) { k.remove(); });
      var d = vp.video.duration || 1;
      tracks.forEach(function (tr) { Object.keys(tr.keyframes).forEach(function (k) { var m = el('div', { class: 'ws-keyframe', style: 'left:' + (parseFloat(k) / d * 100) + '%;background:' + (tr.label.color || '#E60012') }); timeline.appendChild(m); }); });
    }
    function renderList() {
      listEl.innerHTML = '';
      if (!tracks.length) { listEl.appendChild(el('div', { class: 'text-sm text-secondary', text: '暂无目标' })); return; }
      tracks.forEach(function (tr, i) {
        var row = el('div', { class: 'ws-anno-item' + (i === sel ? ' selected' : '') });
        row.appendChild(el('span', { class: 'ws-label-dot', style: 'background:' + (tr.label.color || '#666') }));
        row.appendChild(el('span', { style: 'flex:1', text: tr.label.name + ' #' + tr.id + ' · ' + Object.keys(tr.keyframes).length + ' 关键帧' }));
        var del = el('button', { class: 'btn btn-sm btn-ghost danger', text: '删除' });
        del.addEventListener('click', function () { pushHist(); tracks.splice(i, 1); sel = -1; renderList(); renderTimeline(); draw(); ctx.onChange(); });
        row.appendChild(del);
        row.addEventListener('click', function (e) { if (e.target === del) return; sel = i; renderList(); draw(); });
        listEl.appendChild(row);
      });
    }
    renderList();

    return {
      getResult: function () { return { type: 'frame', shape: 'rect', tracks: tracks }; },
      setResult: function (d) { if (d && d.tracks) { tracks = d.tracks; nextId = tracks.reduce(function (m, t2) { return Math.max(m, t2.id || 0); }, 0) + 1; renderList(); renderTimeline(); draw(); } },
      undo: function () { if (history.length) { tracks = JSON.parse(history.pop()); sel = -1; renderList(); renderTimeline(); draw(); ctx.onChange(); } },
      destroy: function () { window.removeEventListener('mousemove', onMove); window.removeEventListener('mouseup', onUp); window.removeEventListener('resize', sizeOverlay); }
    };
  }

  WS.setBoxRenderer(BoxRenderer);
  WS.setFrameRenderer(FrameRenderer);
})();
