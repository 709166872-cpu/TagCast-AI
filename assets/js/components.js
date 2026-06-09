/* ============================================
   TAGCAST — Reusable Components
   ============================================ */

/* ---------- Skeleton Loaders ---------- */
function SkeletonTable(container, opts) {
  opts = opts || {};
  var rows = opts.rows || 5;
  var cols = opts.cols || 4;
  var html = '<div class="skeleton-table">';
  html += '<div class="skeleton-table-header">';
  for (var c = 0; c < cols; c++) html += '<div class="skeleton" style="width:' + (60 + Math.random() * 40) + '%"></div>';
  html += '</div>';
  for (var r = 0; r < rows; r++) {
    html += '<div class="skeleton-table-row">';
    for (var c2 = 0; c2 < cols; c2++) html += '<div class="skeleton" style="width:' + (50 + Math.random() * 50) + '%"></div>';
    html += '</div>';
  }
  html += '</div>';
  container.innerHTML = html;
}

function SkeletonStats(container, count) {
  count = count || 4;
  var html = '<div class="stat-grid">';
  for (var i = 0; i < count; i++) {
    html += '<div class="stat-card"><div class="skeleton skeleton-text short"></div><div class="skeleton skeleton-heading" style="width:60%"></div><div class="skeleton skeleton-text" style="width:45%"></div></div>';
  }
  html += '</div>';
  container.innerHTML = html;
}

function SkeletonCards(container, count) {
  count = count || 3;
  var html = '<div class="grid grid-3 gap-16">';
  for (var i = 0; i < count; i++) {
    html += '<div class="card"><div class="card-body"><div class="skeleton skeleton-heading"></div><div class="skeleton skeleton-text"></div><div class="skeleton skeleton-text medium"></div><div class="skeleton skeleton-text short"></div></div></div>';
  }
  html += '</div>';
  container.innerHTML = html;
}

/* ---------- HTML Escape Utility ---------- */
function escapeHtml(str) {
  if (str == null) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

/* ---------- Table batch selection (select-all + batch delete) ---------- */
// Wires a .data-table's header "select all" checkbox to its body row
// checkboxes, and toggles a batch action bar. Call `.rewire()` after each
// time the table body is re-rendered (rows replaced). Row checkboxes must
// carry a `data-id` attribute identifying the row.
function TableBatch(config) {
  var table = config.table;

  function update() {
    var all = table.querySelectorAll('tbody .row-checkbox');
    var checked = table.querySelectorAll('tbody .row-checkbox:checked');
    var header = table.querySelector('thead .row-checkbox');
    if (header) {
      header.checked = all.length > 0 && checked.length === all.length;
      header.indeterminate = checked.length > 0 && checked.length < all.length;
    }
    if (config.bar) config.bar.style.display = checked.length ? 'flex' : 'none';
    if (config.countEl) config.countEl.textContent = checked.length;
  }

  function selectedIds() {
    return Array.prototype.map.call(
      table.querySelectorAll('tbody .row-checkbox:checked'),
      function (cb) { return cb.dataset.id; }
    ).filter(function (x) { return x != null && x !== ''; });
  }

  function rewire() {
    var header = table.querySelector('thead .row-checkbox');
    if (header) {
      // Replace to clear any stale listeners from a previous render
      var fresh = header.cloneNode(true);
      header.parentNode.replaceChild(fresh, header);
      fresh.addEventListener('change', function () {
        var checked = fresh.checked;
        table.querySelectorAll('tbody .row-checkbox').forEach(function (cb) { cb.checked = checked; });
        update();
      });
    }
    table.querySelectorAll('tbody .row-checkbox').forEach(function (cb) {
      cb.addEventListener('change', update);
    });
    update();
  }

  return { rewire: rewire, selectedIds: selectedIds, update: update };
}

/* ---------- Data Table ---------- */
function DataTable(container, config) {
  const {
    columns,
    rows,
    selectable = true,
    onRowAction,
    sortable = true,
  } = config;

  let selectedRows = new Set();
  let sortCol = null;
  let sortDir = 'asc';

  function render() {
    const table = document.createElement('table');
    table.className = 'data-table';

    const thead = document.createElement('thead');
    const headTr = document.createElement('tr');
    if (selectable) {
      const th = document.createElement('th');
      th.className = 'col-checkbox';
      const cb = document.createElement('input');
      cb.type = 'checkbox';
      cb.className = 'row-checkbox';
      cb.addEventListener('change', () => {
        if (cb.checked) {
          selectedRows = new Set(rows.map((_, i) => i));
        } else {
          selectedRows = new Set();
        }
        cb.indeterminate = false;
        renderBody();
      });
      th.appendChild(cb);
      headTr.appendChild(th);
    }
    columns.forEach((col, ci) => {
      const th = document.createElement('th');
      th.textContent = col.label;
      if (sortable && col.sortable !== false) {
        th.style.cursor = 'pointer';
        th.addEventListener('click', () => {
          if (sortCol === ci) {
            sortDir = sortDir === 'asc' ? 'desc' : 'asc';
          } else {
            sortCol = ci;
            sortDir = 'asc';
          }
          th.textContent = col.label + (sortDir === 'asc' ? ' ↑' : ' ↓');
          headTr.querySelectorAll('th').forEach((h, hi) => {
            if (hi !== ci + (selectable ? 1 : 0)) {
              const c = columns[selectable ? hi - 1 : hi];
              if (c) h.textContent = c.label;
            }
          });
        });
      }
      headTr.appendChild(th);
    });
    thead.appendChild(headTr);
    table.appendChild(thead);

    const tbody = document.createElement('tbody');
    tbody.id = 'dt-body-' + Math.random().toString(36).slice(2, 8);
    table.appendChild(tbody);

    container.innerHTML = '';
    container.appendChild(table);
    renderBody();
  }

  function renderBody() {
    const tbody = container.querySelector('tbody');
    tbody.innerHTML = '';
    rows.forEach((row, ri) => {
      const tr = document.createElement('tr');
      if (selectable) {
        const td = document.createElement('td');
        const cb = document.createElement('input');
        cb.type = 'checkbox';
        cb.className = 'row-checkbox';
        cb.checked = selectedRows.has(ri);
        cb.addEventListener('change', () => {
          if (cb.checked) selectedRows.add(ri); else selectedRows.delete(ri);
          updateBulkState();
        });
        td.appendChild(cb);
        tr.appendChild(td);
      }
      columns.forEach(col => {
        const td = document.createElement('td');
        if (col.className) td.className = col.className;
        if (col.render) {
          const rendered = col.render(row);
          if (typeof rendered === 'string') {
            const frag = document.createElement('span');
            frag.textContent = rendered;
            td.appendChild(frag);
          } else if (rendered instanceof Node) {
            td.appendChild(rendered);
          } else {
            td.textContent = String(rendered || '');
          }
        } else {
          td.textContent = row[col.key] || '';
        }
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
  }

  function updateBulkState() {
    const headerCb = container.querySelector('thead .row-checkbox');
    if (headerCb) {
      headerCb.checked = selectedRows.size === rows.length && rows.length > 0;
      headerCb.indeterminate = selectedRows.size > 0 && selectedRows.size < rows.length;
    }
  }

  render();
  return { getSelected: () => [...selectedRows], render };
}

/* ---------- Stat Grid ---------- */
function StatGrid(container, stats) {
  const grid = document.createElement('div');
  grid.className = 'stat-grid';
  stats.forEach(s => {
    const card = document.createElement('div');
    card.className = 'stat-card' + (s.accent ? ' accent' : '');
    var label = document.createElement('div'); label.className = 'stat-label'; label.textContent = s.label;
    var value = document.createElement('div'); value.className = 'stat-value'; value.textContent = s.value;
    var sub = document.createElement('div'); sub.className = 'stat-sub'; sub.textContent = s.sub || '';
    card.appendChild(label); card.appendChild(value); card.appendChild(sub);
    grid.appendChild(card);
  });
  container.innerHTML = '';
  container.appendChild(grid);
}

/* ---------- Pagination ---------- */
function getVisiblePages(current, total) {
  if (total <= 7) {
    var pages = [];
    for (var i = 1; i <= total; i++) pages.push(i);
    return pages;
  }
  var result = [1];
  if (current > 3) result.push('...');
  var start = Math.max(2, current - 1);
  var end = Math.min(total - 1, current + 1);
  for (var j = start; j <= end; j++) result.push(j);
  if (current < total - 2) result.push('...');
  result.push(total);
  return result;
}

function Pagination(container, config) {
  const { current = 1, totalPages = 1, totalItems, perPage, onPageChange } = config;
  let page = current;

  function render() {
    container.innerHTML = '';
    const wrap = document.createElement('div');
    wrap.className = 'flex justify-between items-center mt-16';

    if (totalItems != null && perPage) {
      const info = document.createElement('span');
      info.className = 'text-sm text-secondary';
      const start = (page - 1) * perPage + 1;
      const end = Math.min(page * perPage, totalItems);
      info.textContent = `显示 ${start}-${end} / 共 ${totalItems} 条`;
      wrap.appendChild(info);
    }

    const nav = document.createElement('div');
    nav.className = 'pagination';

    const prev = document.createElement('div');
    prev.className = 'page-btn' + (page <= 1 ? ' disabled' : '');
    prev.textContent = '‹';
    if (page > 1) prev.addEventListener('click', () => goTo(page - 1));
    nav.appendChild(prev);

    var visiblePages = getVisiblePages(page, totalPages);
    visiblePages.forEach(function(p) {
      if (p === '...') {
        const ellipsis = document.createElement('div');
        ellipsis.className = 'page-btn disabled';
        ellipsis.textContent = '…';
        nav.appendChild(ellipsis);
      } else {
        const btn = document.createElement('div');
        btn.className = 'page-btn' + (p === page ? ' active' : '');
        btn.textContent = p;
        btn.addEventListener('click', () => goTo(p));
        nav.appendChild(btn);
      }
    });

    const next = document.createElement('div');
    next.className = 'page-btn' + (page >= totalPages ? ' disabled' : '');
    next.textContent = '›';
    if (page < totalPages) next.addEventListener('click', () => goTo(page + 1));
    nav.appendChild(next);

    wrap.appendChild(nav);
    container.appendChild(wrap);
  }

  function goTo(p) {
    page = p;
    render();
    if (onPageChange) onPageChange(page);
  }

  render();
  return { goTo, render };
}

/* ---------- Wizard Controller ---------- */
function WizardController(container) {
  var steps = container.querySelectorAll('.wizard-step');
  var currentStep = 0;

  function updateUI() {
    steps.forEach(function(step, i) {
      step.classList.remove('active', 'done');
      if (i < currentStep) step.classList.add('done');
      if (i === currentStep) step.classList.add('active');
    });
  }

  function goTo(index) {
    if (index >= 0 && index < steps.length) {
      currentStep = index;
      updateUI();
    }
  }

  steps.forEach(function(step, i) {
    step.style.cursor = 'pointer';
    step.addEventListener('click', function() {
      if (i <= currentStep + 1) goTo(i);
    });
  });

  updateUI();
  return { goTo: goTo, next: function() { goTo(currentStep + 1); }, prev: function() { goTo(currentStep - 1); }, current: function() { return currentStep; } };
}

/* ---------- Workspace Toolbar ---------- */
function WorkspaceToolbar(container, config) {
  const { backHref, backLabel, projectName, badge, projectId, progress, actions } = config;
  container.innerHTML = '';
  container.className = 'workspace-toolbar-main';

  const left = document.createElement('div');
  left.className = 'flex items-center gap-8';

  var backLink = document.createElement('a');
  backLink.href = backHref;
  backLink.className = 'btn btn-sm btn-ghost';
  backLink.textContent = backLabel || '← 返回项目';
  left.appendChild(backLink);

  var divider = document.createElement('div');
  divider.className = 'toolbar-divider';
  left.appendChild(divider);

  var nameSpan = document.createElement('span');
  nameSpan.className = 'font-bold text-sm';
  nameSpan.textContent = projectName;
  left.appendChild(nameSpan);

  if (badge) {
    var badgeSpan = document.createElement('span');
    badgeSpan.className = 'badge ' + (badge.class || '');
    badgeSpan.textContent = badge.text;
    left.appendChild(badgeSpan);
  }
  if (projectId) {
    var idSpan = document.createElement('span');
    idSpan.className = 'mono text-xs text-secondary';
    idSpan.textContent = projectId;
    left.appendChild(idSpan);
  }
  container.appendChild(left);

  if (progress || actions) {
    const right = document.createElement('div');
    right.className = 'flex items-center gap-8';
    if (progress) {
      right.innerHTML = `
        <span class="text-xs text-secondary">进度 ${progress.current} / ${progress.total}</span>
        <div class="progress-bar" style="width:120px;height:4px"><div class="progress-fill" style="width:${progress.percent}%;background:var(--success)"></div></div>
        <span class="text-xs font-bold">${progress.percent}%</span>
        <div class="toolbar-divider"></div>`;
    }
    if (actions) {
      actions.forEach(a => {
        const btn = document.createElement('button');
        btn.className = `btn btn-sm ${a.class || 'btn-secondary'}`;
        btn.textContent = a.label;
        if (a.onClick) btn.addEventListener('click', a.onClick);
        right.appendChild(btn);
      });
    }
    container.appendChild(right);
  }
}

/* ============================================
   Form Validation
   ============================================ */
function FormValidator(formContainer, rules) {
  const fields = {};

  Object.keys(rules).forEach(name => {
    const rule = rules[name];
    const group = formContainer.querySelector(`[data-field="${name}"]`);
    if (!group) return;

    const input = group.querySelector('.form-input, .form-select, .form-textarea');
    if (!input) return;

    const label = group.querySelector('.form-label');
    if (label && rule.required) {
      const star = document.createElement('span');
      star.className = 'required';
      star.textContent = '*';
      label.appendChild(star);
    }

    let errorEl = group.querySelector('.form-error-msg');
    if (!errorEl) {
      errorEl = document.createElement('div');
      errorEl.className = 'form-error-msg';
      const hint = group.querySelector('.form-hint');
      if (hint) hint.after(errorEl);
      else input.after(errorEl);
    }

    fields[name] = { input, group, errorEl, rule, touched: false };

    input.addEventListener('blur', () => {
      fields[name].touched = true;
      validateField(name);
    });
    input.addEventListener('input', () => {
      if (fields[name].touched) validateField(name);
    });
  });

  function validateField(name) {
    const f = fields[name];
    if (!f) return true;
    const { input, group, errorEl, rule } = f;
    const val = input.value.trim();

    if (rule.required && !val) {
      group.classList.add('has-error');
      errorEl.textContent = rule.message || '此字段为必填项';
      errorEl.style.display = 'block';
      return false;
    }
    if (rule.minLength && val.length < rule.minLength) {
      group.classList.add('has-error');
      errorEl.textContent = `至少需要 ${rule.minLength} 个字符`;
      errorEl.style.display = 'block';
      return false;
    }
    if (rule.pattern && !rule.pattern.test(val)) {
      group.classList.add('has-error');
      errorEl.textContent = rule.patternMessage || '格式不正确';
      errorEl.style.display = 'block';
      return false;
    }
    if (rule.custom && !rule.custom(val)) {
      group.classList.add('has-error');
      errorEl.textContent = rule.message || '输入无效';
      errorEl.style.display = 'block';
      return false;
    }

    group.classList.remove('has-error');
    errorEl.style.display = 'none';
    return true;
  }

  function validateAll() {
    let valid = true;
    let firstError = null;
    Object.keys(fields).forEach(name => {
      if (!validateField(name)) {
        valid = false;
        if (!firstError) firstError = fields[name].input;
      }
    });
    if (firstError) firstError.focus();
    return valid;
  }

  return { validateField, validateAll };
}

function initSplitValidation(container) {
  const inputs = container.querySelectorAll('.split-input');
  const indicator = container.querySelector('.split-total');
  if (!inputs.length || !indicator) return;

  function check() {
    let sum = 0;
    inputs.forEach(inp => { sum += parseInt(inp.value) || 0; });
    indicator.textContent = `合计: ${sum}%`;
    if (sum === 100) {
      indicator.className = 'split-total valid';
    } else {
      indicator.className = 'split-total error';
    }
  }
  inputs.forEach(inp => inp.addEventListener('input', check));
  check();
}

/* ============================================
   Annotation Canvas (Rectangle Drawing)
   ============================================ */
class AnnotationCanvas {
  constructor(container, config = {}) {
    this.container = container;
    this.labels = config.labels || [
      { id: 'vehicle', name: '车辆', color: '#E60012' },
      { id: 'pedestrian', name: '行人', color: '#2563EB' },
      { id: 'bicycle', name: '自行车', color: '#16A34A' },
      { id: 'road', name: '道路', color: '#F59E0B' },
      { id: 'sign', name: '交通标志', color: '#8B5CF6' },
    ];
    this.activeLabel = this.labels[0];
    this.annotations = config.annotations || [];
    this.selectedIdx = -1;
    this.mode = 'draw';
    this.drawing = false;
    this.dragging = false;
    this.resizing = false;
    this.startX = 0;
    this.startY = 0;
    this.dragOffsetX = 0;
    this.dragOffsetY = 0;
    this.nextId = this.annotations.length + 1;
    this.onUpdate = config.onUpdate || null;
    this.listContainer = config.listContainer || null;
    this.paletteContainer = config.paletteContainer || null;
    this.countEl = config.countEl || null;

    this.bgColor = '#d4d4d4';
    this.bgText = config.bgText || '场景图片';

    this._init();
  }

  _init() {
    this.canvas = document.createElement('canvas');
    this.canvas.className = 'annotation-canvas';
    this.canvas.width = 720;
    this.canvas.height = 480;
    this.ctx = this.canvas.getContext('2d');

    this.container.innerHTML = '';
    this.container.appendChild(this.canvas);

    this.canvas.addEventListener('mousedown', e => this._onMouseDown(e));
    this.canvas.addEventListener('mousemove', e => this._onMouseMove(e));
    this.canvas.addEventListener('mouseup', e => this._onMouseUp(e));
    this.canvas.addEventListener('mouseleave', () => this._onMouseUp());
    document.addEventListener('keydown', e => this._onKeyDown(e));

    if (this.paletteContainer) this._renderPalette();
    this._render();
    this._renderList();
  }

  _getMousePos(e) {
    const rect = this.canvas.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    const scaleX = this.canvas.width / (rect.width * dpr);
    const scaleY = this.canvas.height / (rect.height * dpr);
    return {
      x: (e.clientX - rect.left) * dpr * scaleX,
      y: (e.clientY - rect.top) * dpr * scaleY
    };
  }

  _hitTest(x, y) {
    for (let i = this.annotations.length - 1; i >= 0; i--) {
      const a = this.annotations[i];
      if (x >= a.x && x <= a.x + a.w && y >= a.y && y <= a.y + a.h) {
        return i;
      }
    }
    return -1;
  }

  _hitResizeHandle(x, y, idx) {
    if (idx < 0) return false;
    const a = this.annotations[idx];
    const hx = a.x + a.w;
    const hy = a.y + a.h;
    return Math.abs(x - hx) < 10 && Math.abs(y - hy) < 10;
  }

  _onMouseDown(e) {
    const pos = this._getMousePos(e);
    const hit = this._hitTest(pos.x, pos.y);

    if (this.mode === 'select' || e.ctrlKey || e.metaKey) {
      if (hit >= 0) {
        this.selectedIdx = hit;
        if (this._hitResizeHandle(pos.x, pos.y, hit)) {
          this.resizing = true;
          this.canvas.className = 'annotation-canvas mode-resize';
        } else {
          this.dragging = true;
          this.dragOffsetX = pos.x - this.annotations[hit].x;
          this.dragOffsetY = pos.y - this.annotations[hit].y;
          this.canvas.className = 'annotation-canvas mode-move';
        }
        this._render();
        this._renderList();
        return;
      } else {
        this.selectedIdx = -1;
        this._render();
        this._renderList();
      }
    }

    if (this.mode === 'draw' && hit < 0) {
      this.drawing = true;
      this.startX = pos.x;
      this.startY = pos.y;
      this.currentRect = { x: pos.x, y: pos.y, w: 0, h: 0 };
    }
  }

  _onMouseMove(e) {
    const pos = this._getMousePos(e);

    if (this.drawing && this.currentRect) {
      this.currentRect.w = pos.x - this.startX;
      this.currentRect.h = pos.y - this.startY;
      this._render();
      return;
    }

    if (this.dragging && this.selectedIdx >= 0) {
      const a = this.annotations[this.selectedIdx];
      a.x = Math.max(0, Math.min(this.canvas.width - a.w, pos.x - this.dragOffsetX));
      a.y = Math.max(0, Math.min(this.canvas.height - a.h, pos.y - this.dragOffsetY));
      this._render();
      this._renderList();
      return;
    }

    if (this.resizing && this.selectedIdx >= 0) {
      const a = this.annotations[this.selectedIdx];
      a.w = Math.max(20, pos.x - a.x);
      a.h = Math.max(20, pos.y - a.y);
      this._render();
      this._renderList();
      return;
    }

    if (this.mode === 'select') {
      const hit = this._hitTest(pos.x, pos.y);
      if (hit >= 0 && this._hitResizeHandle(pos.x, pos.y, hit)) {
        this.canvas.style.cursor = 'nwse-resize';
      } else if (hit >= 0) {
        this.canvas.style.cursor = 'move';
      } else {
        this.canvas.style.cursor = 'default';
      }
    }
  }

  _onMouseUp() {
    if (this.drawing && this.currentRect) {
      let { x, y, w, h } = this.currentRect;
      if (w < 0) { x += w; w = -w; }
      if (h < 0) { y += h; h = -h; }
      if (w > 10 && h > 10) {
        this.annotations.push({
          id: this.nextId++,
          x, y, w, h,
          label: this.activeLabel,
        });
        this.selectedIdx = this.annotations.length - 1;
        this._renderList();
        if (this.onUpdate) this.onUpdate(this.annotations);
      }
      this.currentRect = null;
    }
    this.drawing = false;
    this.dragging = false;
    this.resizing = false;
    this.canvas.className = 'annotation-canvas' + (this.mode === 'select' ? ' mode-select' : '');
    this._render();
  }

  _onKeyDown(e) {
    if (e.key === 'Delete' || e.key === 'Backspace') {
      if (this.selectedIdx >= 0 && document.activeElement.tagName !== 'INPUT' && document.activeElement.tagName !== 'TEXTAREA') {
        e.preventDefault();
        this.deleteAnnotation(this.selectedIdx);
      }
    }
    if (e.key === 'Escape') {
      this.selectedIdx = -1;
      this.drawing = false;
      this.currentRect = null;
      this._render();
      this._renderList();
    }
  }

  deleteAnnotation(idx) {
    this.annotations.splice(idx, 1);
    this.selectedIdx = -1;
    this._render();
    this._renderList();
    if (this.onUpdate) this.onUpdate(this.annotations);
  }

  setMode(mode) {
    this.mode = mode;
    this.selectedIdx = -1;
    this.canvas.className = 'annotation-canvas' + (mode === 'select' ? ' mode-select' : '');
    this._render();
    this._renderList();
  }

  setActiveLabel(label) {
    this.activeLabel = label;
    if (this.paletteContainer) this._renderPalette();
  }

  _render() {
    const ctx = this.ctx;
    const W = this.canvas.width;
    const H = this.canvas.height;

    ctx.fillStyle = this.bgColor;
    ctx.fillRect(0, 0, W, H);
    ctx.fillStyle = '#a3a3a3';
    ctx.font = 'bold 28px Inter, sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(this.bgText, W / 2, H / 2);

    this.annotations.forEach((a, i) => {
      const color = a.label.color;
      const selected = i === this.selectedIdx;

      ctx.strokeStyle = color;
      ctx.lineWidth = selected ? 3 : 2;
      ctx.setLineDash(selected ? [6, 3] : []);

      ctx.fillStyle = color + '18';
      ctx.fillRect(a.x, a.y, a.w, a.h);
      ctx.strokeRect(a.x, a.y, a.w, a.h);

      ctx.setLineDash([]);
      ctx.fillStyle = color;
      const labelText = `${a.label.name} #${a.id}`;
      ctx.font = 'bold 11px Inter, sans-serif';
      const tw = ctx.measureText(labelText).width + 8;
      ctx.fillRect(a.x, a.y - 18, tw, 18);
      ctx.fillStyle = '#fff';
      ctx.textAlign = 'left';
      ctx.textBaseline = 'top';
      ctx.fillText(labelText, a.x + 4, a.y - 16);

      if (selected) {
        ctx.fillStyle = '#fff';
        ctx.strokeStyle = color;
        ctx.lineWidth = 2;
        const corners = [
          [a.x, a.y], [a.x + a.w, a.y],
          [a.x, a.y + a.h], [a.x + a.w, a.y + a.h]
        ];
        corners.forEach(([cx, cy]) => {
          ctx.fillRect(cx - 4, cy - 4, 8, 8);
          ctx.strokeRect(cx - 4, cy - 4, 8, 8);
        });
      }
    });

    if (this.currentRect) {
      const { x, y, w, h } = this.currentRect;
      ctx.strokeStyle = this.activeLabel.color;
      ctx.lineWidth = 2;
      ctx.setLineDash([4, 4]);
      ctx.strokeRect(x, y, w, h);
      ctx.setLineDash([]);
      ctx.fillStyle = this.activeLabel.color + '15';
      ctx.fillRect(x, y, w, h);
    }

    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
  }

  _renderList() {
    if (!this.listContainer) return;
    this.listContainer.innerHTML = '';

    if (this.countEl) {
      this.countEl.textContent = `${this.annotations.length} 个对象`;
    }

    this.annotations.forEach((a, i) => {
      const item = document.createElement('div');
      item.className = 'anno-list-item' + (i === this.selectedIdx ? ' selected' : '');

      const dot = document.createElement('div');
      dot.className = 'color-dot';
      dot.style.background = a.label.color;

      const name = document.createElement('span');
      name.className = 'font-medium flex-1';
      name.textContent = `${a.label.name} #${a.id}`;

      const coords = document.createElement('span');
      coords.className = 'mono text-xs text-secondary';
      coords.textContent = `[${Math.round(a.x)},${Math.round(a.y)},${Math.round(a.x + a.w)},${Math.round(a.y + a.h)}]`;

      const del = document.createElement('span');
      del.className = 'anno-delete';
      del.textContent = '删除';
      del.addEventListener('click', e => {
        e.stopPropagation();
        this.deleteAnnotation(i);
      });

      item.appendChild(dot);
      item.appendChild(name);
      item.appendChild(coords);
      item.appendChild(del);

      item.addEventListener('click', () => {
        this.selectedIdx = i;
        this._render();
        this._renderList();
      });

      this.listContainer.appendChild(item);
    });
  }

  _renderPalette() {
    if (!this.paletteContainer) return;
    this.paletteContainer.innerHTML = '';
    this.labels.forEach(label => {
      const chip = document.createElement('span');
      chip.className = 'label-chip' + (label.id === this.activeLabel.id ? ' active' : '');
      if (label.id === this.activeLabel.id) {
        chip.style.background = label.color;
        chip.style.color = '#fff';
      }
      var colorDot = document.createElement('span');
      colorDot.className = 'chip-color';
      colorDot.style.background = label.color;
      chip.appendChild(colorDot);
      chip.appendChild(document.createTextNode(label.name));
      chip.addEventListener('click', () => {
        this.activeLabel = label;
        this._renderPalette();
      });
      this.paletteContainer.appendChild(chip);
    });
  }
}
