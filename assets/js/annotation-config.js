/* ============================================
   TAGCAST — Annotation Config Registry
   Single source of truth for the 模态 × 标注方式 taxonomy.
   Drives: create wizard (step2 methods, step4 params),
   project list badges, and workspace rendering.
   ============================================ */

var ANNO = (function () {
  'use strict';

  /* ---------- Taxonomy ---------- */
  var modalities = [
    { id: 'text', label: '文本', icon: '📝', desc: 'JSON / TXT / CSV / XLSX 文本数据', datasetType: 'text' },
    { id: 'image', label: '图像', icon: '🖼️', desc: '图片类数据集', datasetType: 'image' },
    { id: 'audio', label: '音频', icon: '🎵', desc: '音频类数据集', datasetType: 'audio' },
    { id: 'video', label: '视频', icon: '🎬', desc: '视频类数据集', datasetType: 'video' },
    { id: 'point_cloud', label: '点云', icon: '🧊', desc: '点云类数据集（PCD/PLY…）', datasetType: '3d' }
  ];

  var methods = {
    text: ['label', 'score', 'handwrite', 'rank'],
    image: ['bbox2d', 'label', 'score', 'handwrite'],
    audio: ['label', 'score', 'handwrite'],
    video: ['frame', 'score', 'handwrite'],
    point_cloud: ['cuboid3d', 'tracking3d']
  };

  var methodMeta = {
    label: { label: '标签勾选', icon: '🏷️', desc: '在预设标签里勾选', badge: 'badge-blue', renderer: 'label' },
    score: { label: '打分', icon: '⭐', desc: '按标准打分评级', badge: 'badge-yellow', renderer: 'score' },
    handwrite: { label: '手写', icon: '✍️', desc: '手动填写 / 补充答案', badge: 'badge-dark', renderer: 'handwrite' },
    rank: { label: '排序 / 选最佳', icon: '↕️', desc: '多答案排序或选最佳', badge: 'badge-dark', renderer: 'rank' },
    bbox2d: { label: '方框 / 不规则框', icon: '⬛', desc: '矩形 / 多边形 / 关键点 / 分割', badge: 'badge-yellow', renderer: 'bbox2d' },
    frame: { label: '帧标注', icon: '🎞️', desc: '视频帧拉框 + 关键帧插值', badge: 'badge-yellow', renderer: 'frame' },
    cuboid3d: { label: '3D 包围盒', icon: '📦', desc: '点云 3D 长方体标注', badge: 'badge-blue', renderer: 'cuboid3d' },
    tracking3d: { label: '点云目标跟踪', icon: '🎯', desc: '跨帧跟踪同一目标', badge: 'badge-blue', renderer: 'tracking3d' }
  };

  var DEFAULT_COLORS = ['#E60012', '#2563EB', '#16A34A', '#F59E0B', '#8B5CF6', '#EC4899', '#06B6D4', '#14B8A6', '#F97316', '#6366F1'];

  /* ---------- Lookups ---------- */
  function modalityMeta(id) {
    for (var i = 0; i < modalities.length; i++) if (modalities[i].id === id) return modalities[i];
    return { id: id, label: id, icon: '•', desc: '' };
  }
  function methodsFor(modality) { return methods[modality] || []; }
  function meta(method) { return methodMeta[method] || { label: method, icon: '•', desc: '', badge: 'badge-dark', renderer: method }; }
  function datasetTypeFor(modality) { return modalityMeta(modality).datasetType; }
  function isTextMethod(method) { return method === 'label' || method === 'score' || method === 'handwrite' || method === 'rank'; }

  /* ---------- DOM helpers ---------- */
  function _el(tag, attrs, children) {
    var e = document.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(function (k) {
      if (k === 'class') e.className = attrs[k];
      else if (k === 'text') e.textContent = attrs[k];
      else if (k === 'html') e.innerHTML = attrs[k];
      else if (k === 'style') e.style.cssText = attrs[k];
      else e.setAttribute(k, attrs[k]);
    });
    (children || []).forEach(function (c) { if (c) e.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); });
    return e;
  }
  function _group(labelText, control, hint) {
    var g = _el('div', { class: 'form-group' });
    g.appendChild(_el('label', { class: 'form-label', text: labelText }));
    g.appendChild(control);
    if (hint) g.appendChild(_el('div', { class: 'form-hint', text: hint }));
    return g;
  }
  function _select(options, value) {
    var s = _el('select', { class: 'form-select' });
    options.forEach(function (o) {
      var opt = _el('option', { value: o.value, text: o.label });
      if (String(o.value) === String(value)) opt.selected = true;
      s.appendChild(opt);
    });
    return s;
  }
  function _seg(options, value) {
    // segmented single-choice control; returns a wrapper with .value getter
    var wrap = _el('div', { class: 'anno-seg' });
    var current = value != null ? value : (options[0] && options[0].value);
    options.forEach(function (o) {
      var b = _el('button', { type: 'button', class: 'anno-seg-btn', text: o.label });
      if (String(o.value) === String(current)) b.classList.add('active');
      b.addEventListener('click', function () {
        current = o.value;
        wrap.querySelectorAll('.anno-seg-btn').forEach(function (x) { x.classList.remove('active'); });
        b.classList.add('active');
        wrap.dispatchEvent(new CustomEvent('seg-change', { detail: current }));
      });
      wrap.appendChild(b);
    });
    Object.defineProperty(wrap, 'value', { get: function () { return current; } });
    return wrap;
  }
  function _number(value, min, max, placeholder) {
    var i = _el('input', { class: 'form-input', type: 'number', placeholder: placeholder || '' });
    if (min != null) i.min = min;
    if (max != null) i.max = max;
    if (value != null) i.value = value;
    return i;
  }

  /* ---------- Custom label editor (自定义标签) ---------- */
  function _labelEditor(existing) {
    var box = _el('div', { class: 'anno-label-editor' });
    var list = _el('div', {});
    box.appendChild(list);
    function addRow(lbl) {
      var idx = list.children.length;
      var color = (lbl && lbl.color) || DEFAULT_COLORS[idx % DEFAULT_COLORS.length];
      var row = _el('div', { class: 'anno-label-row' });
      var sw = _el('input', { type: 'color', class: 'anno-label-color', value: color });
      var name = _el('input', { class: 'form-input', placeholder: '标签名称', style: 'flex:1' });
      if (lbl && lbl.name) name.value = lbl.name;
      var key = _el('span', { class: 'anno-key', text: idx < 9 ? String(idx + 1) : '-' });
      var del = _el('button', { type: 'button', class: 'btn btn-sm btn-ghost danger', text: '删除' });
      del.addEventListener('click', function () { row.remove(); });
      row.appendChild(sw); row.appendChild(name); row.appendChild(key); row.appendChild(del);
      list.appendChild(row);
      return row;
    }
    (existing && existing.length ? existing : [{}, {}]).forEach(addRow);
    var add = _el('button', { type: 'button', class: 'btn btn-sm btn-secondary mt-8', text: '+ 添加标签' });
    add.addEventListener('click', function () { addRow({}); });
    box.appendChild(add);
    box.getLabels = function () {
      var out = [];
      list.querySelectorAll('.anno-label-row').forEach(function (r, i) {
        var n = r.querySelector('.form-input').value.trim();
        if (n) out.push({ name: n, color: r.querySelector('.anno-label-color').value, key: i < 9 ? String(i + 1) : null });
      });
      return out;
    };
    return box;
  }

  /* ---------- Label source (标签库 / 自定义) ---------- */
  async function _labelSource(modality, existing, allowPreset) {
    var wrap = _el('div', {});
    var srcVal = (existing && existing.label_source) || 'library';
    var srcOptions = [{ value: 'library', label: allowPreset ? '预设类别库' : '标签库选择' }, { value: 'custom', label: '自定义' }];
    var seg = _seg(srcOptions, srcVal);
    wrap.appendChild(_group('标签来源', seg));

    var libBox = _el('div', {});
    var setSelect = _select([{ value: '', label: '加载中…' }], existing && existing.label_set_id);
    libBox.appendChild(_group('选择标签集', setSelect, '来自标签库，可在「标签库」页维护'));
    var sets = [];
    try {
      sets = await api.labels.list({ modality: modality });
      var opts = [{ value: '', label: sets.length ? '请选择标签集' : '（标签库为空，请先创建或改用自定义）' }];
      sets.forEach(function (s) { opts.push({ value: s.id, label: s.name + ' (' + ((s.labels || []).length) + ' 标签)' }); });
      setSelect.innerHTML = '';
      opts.forEach(function (o) {
        var op = _el('option', { value: o.value, text: o.label });
        if (existing && String(existing.label_set_id) === String(o.value)) op.selected = true;
        setSelect.appendChild(op);
      });
    } catch (e) {
      setSelect.innerHTML = '<option value="">标签库加载失败</option>';
    }

    var custBox = _el('div', {});
    var editor = _labelEditor(existing && existing.label_source === 'custom' ? existing.labels : null);
    custBox.appendChild(_group('自定义标签', editor));

    wrap.appendChild(libBox);
    wrap.appendChild(custBox);
    function sync() {
      libBox.style.display = seg.value === 'library' ? '' : 'none';
      custBox.style.display = seg.value === 'custom' ? '' : 'none';
    }
    seg.addEventListener('seg-change', sync); sync();

    wrap.getValue = function () {
      if (seg.value === 'library') {
        var sid = setSelect.value;
        var set = sets.filter(function (s) { return String(s.id) === String(sid); })[0];
        return { label_source: 'library', label_set_id: sid ? parseInt(sid) : null, labels: (set && set.labels) || [] };
      }
      return { label_source: 'custom', label_set_id: null, labels: editor.getLabels() };
    };
    return wrap;
  }

  /* ---------- Score builder (打分: 角度 × 分数) ---------- */
  function _scoreBuilder(existing) {
    var wrap = _el('div', {});
    var dims = (existing && existing.dimensions) || [{ name: '准确性' }, { name: '完整性' }];
    var scale = (existing && existing.scale) || [{ label: '0' }, { label: '1' }, { label: '2' }];

    var dimCount = _number(dims.length, 2, 10);
    var dimList = _el('div', { class: 'anno-sub-list' });
    var scaleCount = _number(scale.length, 2, 10);
    var scaleList = _el('div', { class: 'anno-sub-list' });

    function renderSub(list, n, items, ph) {
      list.innerHTML = '';
      for (var i = 0; i < n; i++) {
        var v = items[i] || {};
        var inp = _el('input', { class: 'form-input mb-8', placeholder: ph + ' ' + (i + 1) });
        inp.value = v.name != null ? v.name : (v.label != null ? v.label : '');
        list.appendChild(inp);
      }
    }
    function clampCount(input) { var n = parseInt(input.value) || 2; n = Math.max(2, Math.min(10, n)); input.value = n; return n; }
    renderSub(dimList, dims.length, dims, '打分角度');
    renderSub(scaleList, scale.length, scale, '分数内容');
    dimCount.addEventListener('change', function () { renderSub(dimList, clampCount(dimCount), readList(dimList).map(function (x) { return { name: x }; }), '打分角度'); });
    scaleCount.addEventListener('change', function () { renderSub(scaleList, clampCount(scaleCount), readList(scaleList).map(function (x) { return { label: x }; }), '分数内容'); });
    function readList(list) { return Array.prototype.map.call(list.querySelectorAll('.form-input'), function (i) { return i.value.trim(); }); }

    wrap.appendChild(_group('打分角度数量（2–10）', dimCount, '每个角度独立打分，如严谨程度、指令遵循程度'));
    wrap.appendChild(_group('各打分角度内容', dimList));
    wrap.appendChild(_group('分数数量（2–10）', scaleCount, '可填数字或文字，如 0/1/2 或 是/否/中'));
    wrap.appendChild(_group('各分数内容', scaleList));

    wrap.getValue = function () {
      return {
        dimensions: readList(dimList).filter(Boolean).map(function (n) { return { name: n }; }),
        scale: readList(scaleList).filter(Boolean).map(function (l) { return { label: l }; })
      };
    };
    return wrap;
  }

  /* ---------- Field-buttons (选择可修改字段) ---------- */
  function _fieldButtons(fields, selected) {
    var wrap = _el('div', { class: 'anno-field-btns' });
    var sel = {};
    (selected || []).forEach(function (f) { sel[f] = true; });
    (fields || []).forEach(function (f) {
      var b = _el('button', { type: 'button', class: 'anno-chip', text: f });
      if (sel[f]) b.classList.add('active');
      b.addEventListener('click', function () { sel[f] = !sel[f]; b.classList.toggle('active'); });
      wrap.appendChild(b);
    });
    if (!(fields || []).length) wrap.appendChild(_el('span', { class: 'text-sm text-secondary', text: '（未检测到字段）' }));
    wrap.getValue = function () { return Object.keys(sel).filter(function (k) { return sel[k]; }); };
    return wrap;
  }

  /* ============================================================
     buildParamForm — renders the step-4 parameter form for a
     (modality, method) pair into `container`. Returns { getValues, validate }.
     ctx: { fields: [detected dataset field names], existing: prior config }
     ============================================================ */
  async function buildParamForm(container, modality, method, ctx) {
    ctx = ctx || {};
    var fields = ctx.fields || [];
    var ex = ctx.existing || {};
    container.innerHTML = '';
    var parts = {};

    function add(node) { container.appendChild(node); }

    if (method === 'label') {
      var ls = await _labelSource(modality, ex, false); parts.labelSource = ls; add(ls);
      var rule = _seg([{ value: 'single', label: '单选' }, { value: 'multi', label: '多选' }], ex.rule || 'single');
      add(_group('标签规则', rule));
      var required = _seg([{ value: 'yes', label: '必填' }, { value: 'no', label: '非必填' }], ex.required || 'no');
      add(_group('标注是否必填', required));
      var maxSel = _number(ex.max_select != null ? ex.max_select : '', 1, null, '不限可留空');
      add(_group('标签最大可选数量', maxSel, '多选时生效'));
      parts.getValues = function () {
        var l = ls.getValue();
        return Object.assign({}, l, { rule: rule.value, required: required.value, max_select: maxSel.value ? parseInt(maxSel.value) : null });
      };

    } else if (method === 'score') {
      var sb = _scoreBuilder(ex); add(sb);
      parts.getValues = function () { return sb.getValue(); };
      parts.validate = function () {
        var v = sb.getValue();
        if (v.dimensions.length < 1 || v.scale.length < 2) { showToast('请完整填写打分角度与分数内容', 'error'); return false; }
        return true;
      };

    } else if (method === 'handwrite' && modality === 'text') {
      var prefill = _seg([{ value: 'yes', label: '预填原答案' }, { value: 'no', label: '留空' }], ex.prefill_original || 'yes');
      add(_group('在原内容基础上修改', prefill, '选「预填」会把原答案填入编辑框供修改'));
      var edit = _fieldButtons(fields, ex.editable_fields || (fields.length ? [fields[fields.length - 1]] : []));
      add(_group('选择可修改的字段', edit, '点亮表示该字段可改；未点亮则锁定（如问题字段）'));
      parts.getValues = function () { return { prefill_original: prefill.value, editable_fields: edit.getValue() }; };

    } else if (method === 'handwrite') {
      // image / audio / video handwrite
      var imp = _seg([{ value: 'yes', label: '导入同名文字' }, { value: 'no', label: '空白手写' }], ex.import_text || 'no');
      add(_group('文字内容来源', imp, '导入：匹配与媒体同名的 TXT 作为原文（锁定）+ 可改答案；空白：直接手动输入'));
      parts.getValues = function () { return { import_text: imp.value }; };

    } else if (method === 'rank') {
      var qOpts = [{ value: '', label: '（默认第一个字段）' }].concat(fields.map(function (f) { return { value: f, label: f }; }));
      var qf = _select(qOpts, ex.question_field || '');
      add(_group('选择问题字段', qf, '其余字段作为候选答案'));
      var mode = _seg([{ value: 'best', label: '选最佳（单选）' }, { value: 'rank', label: '排序' }], ex.mode || 'best');
      add(_group('标注模式', mode));
      parts.getValues = function () { return { question_field: qf.value || (fields[0] || null), mode: mode.value }; };

    } else if (method === 'bbox2d') {
      var shape = _select([
        { value: 'rect', label: '矩形框' }, { value: 'polygon', label: '多边形' },
        { value: 'keypoint', label: '关键点' }, { value: 'mask', label: '分割掩码' }
      ], ex.shape || 'rect');
      add(_group('标注图形类型', shape));
      var ls2 = await _labelSource(modality, ex, false); parts.labelSource = ls2; add(ls2);
      var overlap = _seg([{ value: 'allow', label: '允许重叠' }, { value: 'deny', label: '禁止重叠' }], ex.overlap || 'allow');
      add(_group('标注重叠', overlap));
      var rotGroup = _group('是否允许旋转框', _seg([{ value: 'yes', label: '允许' }, { value: 'no', label: '不允许' }], ex.rotatable || 'no'));
      var rotSeg = rotGroup.querySelector('.anno-seg');
      add(rotGroup);
      var maxT = _number(ex.max_targets != null ? ex.max_targets : '', 1, null, '不限可留空');
      add(_group('单张图最大标注目标数', maxT));
      function syncShape() { rotGroup.style.display = shape.value === 'rect' ? '' : 'none'; }
      shape.addEventListener('change', syncShape); syncShape();
      parts.getValues = function () {
        var l = ls2.getValue();
        return Object.assign({}, l, { shape: shape.value, overlap: overlap.value, rotatable: shape.value === 'rect' ? rotSeg.value : 'no', max_targets: maxT.value ? parseInt(maxT.value) : null });
      };

    } else if (method === 'frame') {
      var ls3 = await _labelSource(modality, ex, false); parts.labelSource = ls3; add(ls3);
      add(_el('div', { class: 'form-hint mt-8', text: '帧标注仅支持矩形框；在关键帧上调整后，中间帧自动线性插值。' }));
      parts.getValues = function () { return Object.assign({}, ls3.getValue(), { shape: 'rect' }); };

    } else if (method === 'cuboid3d' || method === 'tracking3d') {
      var ls4 = await _labelSource(modality, ex, true); parts.labelSource = ls4; add(ls4);
      var overlap2 = _seg([{ value: 'allow', label: '允许' }, { value: 'deny', label: '禁止' }], ex.overlap || 'allow');
      add(_group('标注重叠规则', overlap2));
      var maxT2 = _number(ex.max_targets != null ? ex.max_targets : '', 1, null, '不限可留空');
      add(_group('单帧最大标注目标数', maxT2));
      if (method === 'tracking3d') add(_el('div', { class: 'form-hint mt-8', text: '跨帧跟踪：首帧标注后，其余帧可拉关键帧，中间时序自动插值，目标 ID 保持一致。' }));
      parts.getValues = function () {
        return Object.assign({}, ls4.getValue(), { overlap: overlap2.value, max_targets: maxT2.value ? parseInt(maxT2.value) : null });
      };
    } else {
      add(_el('div', { class: 'form-hint', text: '该标注方式暂无额外参数。' }));
      parts.getValues = function () { return {}; };
    }

    return {
      getValues: parts.getValues || function () { return {}; },
      validate: parts.validate || function () { return true; }
    };
  }

  return {
    modalities: modalities,
    methods: methods,
    methodMeta: methodMeta,
    DEFAULT_COLORS: DEFAULT_COLORS,
    modalityMeta: modalityMeta,
    methodsFor: methodsFor,
    meta: meta,
    datasetTypeFor: datasetTypeFor,
    isTextMethod: isTextMethod,
    buildParamForm: buildParamForm,
    _el: _el
  };
})();

window.ANNO = ANNO;
