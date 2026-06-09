/* ============================================
   TAGCAST — Config-driven Annotation Workspace
   One engine renders every (modality × method) workspace from the
   project config produced by the create wizard. Point-cloud renderers
   live in annotation-3d.js and are loaded on demand.
   ============================================ */

var WS = (function () {
  'use strict';

  var el = ANNO._el;
  var PAGE_SIZE = 10;
  var BATCH_PAGE_SIZE = 10;
  var state = {
    projectId: null, project: null, queue: [], idx: 0,
    queueTotal: 0, queueSkip: 0,       // pagination
    myStats: null,                       // {my_total, my_done}
    allBatches: [],                      // batch overview
    batchPageStart: 0,                   // batch overview pagination offset
    currentBatchFilter: null,            // null = all, number = filter to that batch
    modality: null, method: null, config: {}, aiAssist: false,
    renderer: null, draftTimer: null
  };

  /* ---------- media + field helpers ---------- */
  function mediaUrl(sample) {
    if (!sample || !sample.url) return null;
    var token = localStorage.getItem('df_token') || '';
    // sample.url is like /uploads/{dataset_id}/{file}; served (auth) at /api/files/uploads/...
    return API_BASE + '/files' + sample.url + '?token=' + encodeURIComponent(token);
  }
  function labelsOf() { return (state.config && state.config.labels) || []; }
  function fieldLabel(key) {
    var fl = (state.config && state.config.field_labels) || {};
    return fl[key] || key;
  }
  function orderedFields(sample) {
    // field_mapping: { displayName: dataField } — iterate in insertion order
    // to produce the ordered list. Each entry becomes a display slot that the
    // annotator sees with the displayName as its heading.
    var map = (state.config && state.config.field_mapping) || {};
    var displayNames = Object.keys(map);
    var out = [];
    var used = {};
    displayNames.forEach(function (displayName, i) {
      var dataField = map[displayName];
      if (dataField && dataField in sample) {
        out.push({ role: i === 0 ? 'question' : ('answer' + i), key: dataField, label: displayName, value: sample[dataField] });
        used[dataField] = 1;
      }
    });
    // Fallback: if no mapping or nothing matched, show all raw fields
    if (!out.length) {
      Object.keys(sample).forEach(function (k) {
        if (k === 'url' || k === 'type' || k === 'filename') return;
        out.push({ role: null, key: k, label: fieldLabel(k), value: sample[k] });
      });
    }
    return out;
  }
  function answersOf(sample) {
    var fields = orderedFields(sample);
    // Everything after the first field is an "answer" (the first is the question)
    return fields.length > 1 ? fields.slice(1) : fields;
  }

  /* ---------- engine ---------- */
  async function init(projectId) {
    state.projectId = projectId;
    try {
      if (projectId) state.project = await api.annotation.projects.get(projectId);
    } catch (e) { /* fall back to queue-derived info */ }
    buildToolbar();
    await loadQueue();
  }

  function buildToolbar() {
    var p = state.project;
    var ms = state.myStats;
    var prog = null;
    if (ms) {
      prog = { current: ms.my_done || 0, total: ms.my_total || 0,
               percent: ms.my_total > 0 ? Math.round((ms.my_done || 0) / ms.my_total * 100) : 0 };
    }
    WorkspaceToolbar(document.getElementById('main-toolbar'), {
      backHref: 'my-tasks.html',
      backLabel: '← 返回任务列表',
      projectName: p ? p.name : '标注工作区',
      projectId: p ? ('ID: ' + p.id) : '',
      progress: prog,
      actions: []  // 提交按钮已在标注操作区内
    });
  }

  async function loadQueue(skip) {
    skip = skip || 0;
    try {
      var res = await api.annotation.workspace.queue(state.projectId, skip, PAGE_SIZE, state.currentBatchFilter);
      state.queue = res.items || [];
      state.queueTotal = res.total || 0;
      state.queueSkip = res.skip || 0;
      state.myStats = res.my_stats || null;
    } catch (e) { showToast('加载队列失败: ' + e.message, 'error'); return; }

    buildToolbar();  // refresh personal progress

    document.getElementById('queue-count').textContent = '待标注 ' + state.queueTotal + ' 条';
    if (!state.queue.length && state.queueTotal === 0) {
      document.getElementById('queue-list').innerHTML = '<div class="empty-state" style="padding:30px 0"><div class="empty-title">队列为空</div><div class="empty-desc">请在项目详情中分配任务</div></div>';
      document.getElementById('ws-media').innerHTML = '<div class="empty-state" style="padding:60px 0"><div class="empty-icon">📭</div><div class="empty-title">暂无待标注数据</div></div>';
      document.getElementById('ws-method-body').innerHTML = '';
      return;
    }
    if (!state.queue.length) {
      // current page exhausted (e.g. submitted all on this page), go back
      loadQueue(Math.max(0, skip - PAGE_SIZE));
      return;
    }
    // derive modality/method/config from first item (queue carries them)
    var first = state.queue[0];
    state.modality = first.modality; state.method = first.annotation_method;
    state.config = first.config || {}; state.aiAssist = !!first.ai_assist;
    renderRules(first.rules);
    renderQueueList();
    renderItem(0);

    // Batch overview (if batches exist)
    state.allBatches = (res.batches && res.batches.length > 1) ? res.batches : [];
    if (state.allBatches.length) {
      renderBatchOverview();
    }
  }

  function renderBatchOverview() {
    var batches = state.allBatches;
    var container = document.getElementById('batch-overview-container');
    if (!container) return;
    container.innerHTML = '';

    var bar = el('div', { class: 'queue-batch-overview' });
    bar.style.cssText = 'border-top:2px solid var(--border);padding:10px';

    var titleRow = el('div', { style: 'display:flex;justify-content:space-between;align-items:center;margin-bottom:6px' });
    titleRow.appendChild(el('div', { class: 'ws-field-label', text: '批次概览 (' + batches.length + ' 批)', style: 'margin:0' }));

    // "Show all" button when filtered
    if (state.currentBatchFilter != null) {
      var allBtn = el('button', { class: 'ws-tbtn', text: '显示全部', style: 'font-size:.72rem;padding:2px 8px' });
      allBtn.addEventListener('click', function () { state.currentBatchFilter = null; state.batchPageStart = 0; loadQueue(0); });
      titleRow.appendChild(allBtn);
    }
    bar.appendChild(titleRow);

    var stageLabels = { annotating: '标注中', qc_ready: '待质检', qc_confirmed: '已质检', audit_ready: '待审核', completed: '已完成', audit_rejected: '已打回' };
    var stageColors = { annotating: '#999', qc_ready: '#f59e0b', qc_confirmed: '#3b82f6', audit_ready: '#8b5cf6', completed: '#22c55e', audit_rejected: '#ef4444' };

    // Paginate batches
    var start = state.batchPageStart || 0;
    var page = batches.slice(start, start + BATCH_PAGE_SIZE);

    page.forEach(function (b) {
      var isActive = state.currentBatchFilter === b.batch_number;
      var row = el('div', { style: 'display:flex;justify-content:space-between;align-items:center;padding:4px 6px;font-size:.76rem;cursor:pointer;border-radius:3px;' + (isActive ? 'background:var(--gray-200);font-weight:700' : '') });
      row.innerHTML = '<span>批次 ' + b.batch_number + ' (' + b.total + '条)</span><span style="color:' + (stageColors[b.stage] || '#999') + '">' + (stageLabels[b.stage] || b.stage) + '</span>';
      row.addEventListener('click', function () {
        state.currentBatchFilter = b.batch_number;
        state.queueSkip = 0;
        loadQueue(0);
      });
      row.addEventListener('mouseenter', function () { if (!isActive) row.style.background = 'var(--gray-100)'; });
      row.addEventListener('mouseleave', function () { if (!isActive) row.style.background = ''; });
      bar.appendChild(row);
    });

    // Batch pagination
    if (batches.length > BATCH_PAGE_SIZE) {
      var nav = el('div', { style: 'display:flex;justify-content:center;gap:6px;margin-top:6px;font-size:.72rem' });
      if (start > 0) {
        var prev = el('button', { class: 'ws-tbtn', text: '上一页', style: 'font-size:.72rem;padding:2px 6px' });
        prev.addEventListener('click', function () { state.batchPageStart = Math.max(0, start - BATCH_PAGE_SIZE); renderBatchOverview(); });
        nav.appendChild(prev);
      }
      nav.appendChild(el('span', { text: (Math.floor(start/BATCH_PAGE_SIZE)+1) + '/' + Math.ceil(batches.length/BATCH_PAGE_SIZE), style: 'padding:2px 4px' }));
      if (start + BATCH_PAGE_SIZE < batches.length) {
        var next = el('button', { class: 'ws-tbtn', text: '下一页', style: 'font-size:.72rem;padding:2px 6px' });
        next.addEventListener('click', function () { state.batchPageStart = start + BATCH_PAGE_SIZE; renderBatchOverview(); });
        nav.appendChild(next);
      }
      bar.appendChild(nav);
    }

    container.appendChild(bar);
    // Fallback for pages without the separate container (e.g. old HTML)
    if (!document.getElementById('batch-overview-container')) {
      document.getElementById('queue-list').appendChild(bar);
    }
  }

  function renderQueueList() {
    var list = document.getElementById('queue-list');
    list.innerHTML = '';
    state.queue.forEach(function (item, i) {
      var row = el('div', { class: 'queue-item' + (i === state.idx ? ' active' : '') });
      var cb = el('input', { type: 'checkbox', class: 'ws-queue-check' });
      cb.addEventListener('click', function (e) { e.stopPropagation(); updateBatchBar(); });
      cb.dataset.taskId = item.task_id;
      var num = el('span', { class: 'q-num', text: '#' + item.task_id });
      var prev = el('span', { class: 'q-preview' });
      var sd = item.sample_data || {};
      var firstVal = sd.filename || Object.values(sd)[0] || ('样本 ' + item.sample_id);
      prev.textContent = String(firstVal).substring(0, 28);
      var stClass = item.status === 'rejected' ? 'rejected' : (item.is_done ? 'done' : 'pending');
      var st = el('span', { class: 'q-status ' + stClass });
      if (item.is_done) st.textContent = '✅';
      row.appendChild(cb); row.appendChild(num); row.appendChild(prev); row.appendChild(st);
      if (item.is_done) row.style.opacity = '0.5';
      row.addEventListener('click', function () { saveDraftNow(); renderItem(i); });
      list.appendChild(row);
    });
    updateBatchBar();
    renderPagination(list);
  }

  function renderPagination(container) {
    var totalPages = Math.max(1, Math.ceil(state.queueTotal / PAGE_SIZE));
    var currentPage = Math.floor(state.queueSkip / PAGE_SIZE) + 1;
    if (totalPages <= 1) return; // no pagination needed

    var bar = el('div', { class: 'queue-pagination' });
    bar.style.cssText = 'display:flex;align-items:center;justify-content:center;gap:6px;padding:10px 0;border-top:1px solid var(--border);flex-wrap:wrap;font-size:.78rem';

    var prevBtn = el('button', { class: 'ws-tbtn', text: '上一页' });
    prevBtn.disabled = currentPage <= 1;
    prevBtn.addEventListener('click', function () { gotoPage(currentPage - 1); });
    bar.appendChild(prevBtn);

    // Show page numbers: first ... cur-1 cur cur+1 ... last
    var pages = [];
    pages.push(1);
    if (currentPage > 3) pages.push('...');
    for (var p = Math.max(2, currentPage - 1); p <= Math.min(totalPages - 1, currentPage + 1); p++) pages.push(p);
    if (currentPage < totalPages - 2) pages.push('...');
    if (totalPages > 1) pages.push(totalPages);

    pages.forEach(function (pg) {
      if (pg === '...') { bar.appendChild(el('span', { text: '…', style: 'padding:0 2px' })); return; }
      var b = el('button', { class: 'ws-tbtn', text: String(pg) });
      if (pg === currentPage) b.style.cssText += ';background:var(--gray-800);color:#fff;border-color:var(--gray-800)';
      b.addEventListener('click', function () { gotoPage(pg); });
      bar.appendChild(b);
    });

    var nextBtn = el('button', { class: 'ws-tbtn', text: '下一页' });
    nextBtn.disabled = currentPage >= totalPages;
    nextBtn.addEventListener('click', function () { gotoPage(currentPage + 1); });
    bar.appendChild(nextBtn);

    // Jump input
    var jumpWrap = el('span', { style: 'display:flex;align-items:center;gap:4px;margin-left:8px' });
    jumpWrap.appendChild(el('span', { text: '跳至' }));
    var jumpInput = el('input', { type: 'number', class: 'form-input', style: 'width:50px;padding:3px 6px;font-size:.78rem;text-align:center' });
    jumpInput.min = 1; jumpInput.max = totalPages;
    jumpInput.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') {
        var v = parseInt(jumpInput.value);
        if (v >= 1 && v <= totalPages) gotoPage(v);
        else showToast('页码范围 1~' + totalPages, 'error', 1500);
      }
    });
    jumpWrap.appendChild(jumpInput);
    jumpWrap.appendChild(el('span', { text: '/' + totalPages + ' 页' }));
    bar.appendChild(jumpWrap);

    container.appendChild(bar);
  }

  function gotoPage(page) {
    var skip = (page - 1) * PAGE_SIZE;
    saveDraftNow();
    loadQueue(skip);
  }

  function checkedTaskIds() {
    return Array.prototype.map.call(document.querySelectorAll('#queue-list .ws-queue-check:checked'), function (c) { return parseInt(c.dataset.taskId); });
  }
  function updateBatchBar() {
    var bar = document.getElementById('ws-batch-bar');
    var ids = checkedTaskIds();
    if (!ids.length) { bar.style.display = 'none'; return; }
    bar.style.display = 'flex';
    bar.querySelector('.batch-count').textContent = '已选 ' + ids.length + ' 条';
  }

  function renderRules(rules) {
    var box = document.getElementById('ws-rules');
    var toggle = document.getElementById('ws-rules-toggle');
    if (!rules) { box.textContent = '（无标注规则）'; toggle.style.display = 'none'; return; }
    box.textContent = rules;
    box.classList.add('collapsed');
    // show toggle only if content overflows 4 lines
    setTimeout(function () {
      if (box.scrollHeight > box.clientHeight + 2) {
        toggle.style.display = 'inline-block'; toggle.textContent = '展开';
      } else { toggle.style.display = 'none'; }
    }, 0);
    toggle.onclick = function () {
      box.classList.toggle('collapsed');
      toggle.textContent = box.classList.contains('collapsed') ? '展开' : '收起';
    };
  }

  function renderReadOnly(mediaEl, methodEl, item) {
    // Media: show sample data fields (reuse the media source renderer for the right modality)
    var sd = item.sample_data || {};
    Object.keys(sd).forEach(function (k) {
      if (k === 'url' || k === 'type') return;
      mediaEl.appendChild(el('div', { class: 'ws-field-label', text: k }));
      var val = typeof sd[k] === 'object' ? JSON.stringify(sd[k], null, 2) : String(sd[k] == null ? '' : sd[k]);
      mediaEl.appendChild(el('pre', { style: 'font-size:.82rem;background:var(--gray-50);border:1px solid var(--border);padding:10px;max-height:240px;overflow:auto;white-space:pre-wrap;border-radius:4px', text: val }));
    });

    // Status badge
    var statusMap = { submitted: '已提交', qc_passed: '质检通过', reviewed: '已审核通过' };
    methodEl.appendChild(el('div', { class: 'ws-batch-bar', style: 'background:var(--success-light,#e8f5e9);border-color:var(--success)', html: '<span class="text-sm">✅ ' + (statusMap[item.status] || '已完成') + '</span>' }));

    // Visual result rendering
    methodEl.appendChild(el('div', { class: 'ws-field-label mt-12', text: '标注结果（只读）' }));
    var r = item.annotation_result || {};
    _renderVisualResult(methodEl, r);

    // Show note
    if (r.note) {
      methodEl.appendChild(el('div', { class: 'ws-field-label mt-12', text: '备注' }));
      var noteBox = el('div', { style: 'padding:8px;background:var(--gray-50);border:1px solid var(--border);border-radius:4px;font-size:.85rem;white-space:pre-wrap' });
      noteBox.textContent = r.note;
      methodEl.appendChild(noteBox);
    }
  }

  function _renderVisualResult(container, r) {
    if (!r || !r.type) {
      var pre = el('pre', { style: 'font-size:.82rem;background:var(--gray-50);border:1px solid var(--border);padding:10px;max-height:300px;overflow:auto;white-space:pre-wrap;border-radius:4px' });
      pre.textContent = JSON.stringify(r || {}, null, 2);
      container.appendChild(pre); return;
    }
    var box = el('div', { style: 'border:1px solid var(--border);border-radius:6px;padding:12px;background:var(--white);margin-bottom:8px' });
    if (r.type === 'label') {
      var wrap = el('div', { style: 'display:flex;flex-wrap:wrap;gap:6px' });
      (r.labels || []).forEach(function(lb) {
        var t = el('span', { text: lb, style: 'display:inline-block;padding:4px 12px;border-radius:4px;font-size:.85rem;font-weight:600;background:var(--gray-800);color:#fff' });
        wrap.appendChild(t);
      });
      if (!(r.labels||[]).length) wrap.appendChild(el('span', { text: '（未选择标签）', class: 'text-sm text-secondary' }));
      box.appendChild(wrap);
    } else if (r.type === 'score') {
      var scores = r.scores || {};
      Object.keys(scores).forEach(function(t) {
        var dims = scores[t] || {};
        Object.keys(dims).forEach(function(d) {
          var row = el('div', { style: 'display:flex;justify-content:space-between;padding:2px 0;font-size:.82rem' });
          row.innerHTML = '<span style="color:var(--text-secondary)">' + d + '</span><span style="font-weight:700">' + dims[d] + '</span>';
          box.appendChild(row);
        });
      });
    } else if (r.type === 'handwrite') {
      var fields = r.fields || (r.text ? {text: r.text} : {});
      Object.keys(fields).forEach(function(k) {
        var v = el('div', { style: 'padding:6px;background:var(--gray-50);border:1px solid var(--border);border-radius:4px;font-size:.85rem;white-space:pre-wrap;max-height:200px;overflow:auto' });
        v.textContent = fields[k]; box.appendChild(v);
      });
    } else if (r.type === 'rank') {
      if (r.best) box.appendChild(el('div', { text: '最佳：' + r.best, style: 'font-weight:700;font-size:.88rem;color:var(--success)' }));
      (r.order||[]).forEach(function(item, i) { box.appendChild(el('div', { text: (i+1) + '. ' + item, style: 'font-size:.82rem;padding:2px 0' })); });
    } else {
      var pre = el('pre', { style: 'font-size:.82rem;background:var(--gray-50);border:1px solid var(--border);padding:10px;overflow:auto;white-space:pre-wrap;border-radius:4px' });
      pre.textContent = JSON.stringify(r, null, 2); box.appendChild(pre);
    }
    container.appendChild(box);
  }

  function renderItem(i) {
    if (i < 0 || i >= state.queue.length) return;
    state.idx = i;
    renderQueueList();
    var item = state.queue[i];
    document.getElementById('sample-label').textContent = '任务 #' + item.task_id + ' · 样本 #' + item.sample_id;

    var mediaEl = document.getElementById('ws-media');
    var methodEl = document.getElementById('ws-method-body');
    mediaEl.innerHTML = ''; methodEl.innerHTML = '';
    if (state.renderer && state.renderer.destroy) state.renderer.destroy();

    // Read-only mode for done items (submitted/qc_passed/reviewed)
    if (item.is_done) {
      renderReadOnly(mediaEl, methodEl, item);
      renderAIPanel(item);
      return;
    }

    var ctx = {
      sample: item.sample_data || {}, config: state.config, modality: state.modality,
      onChange: scheduleDraft, labels: labelsOf(),
      helpers: { mediaUrl: mediaUrl, orderedFields: orderedFields, answersOf: answersOf, fieldLabel: fieldLabel }
    };

    var factory = RENDERERS[state.method];
    if (!factory) { methodEl.innerHTML = '<div class="text-sm text-red">未知标注方式: ' + state.method + '</div>'; return; }
    state.renderer = factory(mediaEl, methodEl, ctx);

    // restore prior result or draft
    var restore = item.draft || item.annotation_result;
    if (restore && state.renderer.setResult) { try { state.renderer.setResult(restore); } catch (e) {} }

    // note box + reject reason
    if (item.reject_comment) {
      methodEl.insertBefore(el('div', { class: 'ws-batch-bar', style: 'background:var(--red-light);border-color:var(--red)', html: '<span class="text-sm">⚠ 被打回：' + (item.reject_comment || '') + '</span>' }), methodEl.firstChild);
    }
    var noteWrap = el('div', { class: 'form-group mt-16' });
    noteWrap.appendChild(el('label', { class: 'ws-field-label', text: '备注（可选）' }));
    var note = el('textarea', { class: 'form-textarea ws-note', id: 'ws-note', placeholder: '记录存在的问题，备注非必填' });
    if (restore && restore.note) note.value = restore.note;
    note.addEventListener('input', scheduleDraft);
    noteWrap.appendChild(note);
    methodEl.appendChild(noteWrap);

    // action buttons
    var actions = el('div', { class: 'flex justify-between gap-12 mt-16' });
    var undoBtn = el('button', { class: 'btn btn-secondary', text: '↶ 撤销' });
    undoBtn.addEventListener('click', function () { if (state.renderer.undo) state.renderer.undo(); });
    var right = el('div', { class: 'flex gap-12' });
    var skipBtn = el('button', { class: 'btn btn-ghost', text: '跳过' });
    skipBtn.addEventListener('click', nextItem);
    var submitBtn = el('button', { class: 'btn btn-primary', text: '提交' });
    submitBtn.addEventListener('click', submit);
    right.appendChild(skipBtn); right.appendChild(submitBtn);
    actions.appendChild(undoBtn); actions.appendChild(right);
    methodEl.appendChild(actions);

    renderAIPanel(item);
  }

  function renderAIPanel(item) {
    var panel = document.getElementById('ai-panel');
    if (!state.aiAssist) { panel.style.display = 'none'; return; }
    panel.style.display = 'block';
    panel.innerHTML = '';
    panel.appendChild(el('div', { class: 'ai-title', text: '🤖 AI 辅助（模拟）' }));
    var sugg = el('div', { class: 'ai-suggestion', id: 'ai-sugg', text: item.ai_suggestion ? JSON.stringify(item.ai_suggestion) : '点击下方按钮获取 AI 推荐' });
    panel.appendChild(sugg);
    var acts = el('div', { class: 'ai-actions' });
    var getBtn = el('button', { class: 'ai-btn', text: '获取推荐' });
    getBtn.addEventListener('click', requestAI);
    var adoptBtn = el('button', { class: 'ai-btn accept', text: '采纳' });
    adoptBtn.addEventListener('click', function () { adoptAI(item.ai_suggestion); });
    acts.appendChild(getBtn); acts.appendChild(adoptBtn);
    panel.appendChild(acts);
  }

  async function requestAI() {
    var item = state.queue[state.idx];
    try {
      var res = await api.annotation.workspace.aiSuggest({ task_id: item.task_id });
      item.ai_suggestion = res.suggestion;
      document.getElementById('ai-sugg').textContent = JSON.stringify(res.suggestion);
      showToast('已生成 AI 推荐（模拟）', 'success', 1500);
    } catch (e) { showToast('AI 失败: ' + e.message, 'error'); }
  }
  function adoptAI(suggestion) {
    if (!suggestion) { showToast('请先获取推荐', 'info'); return; }
    if (state.renderer && state.renderer.applyAI) { state.renderer.applyAI(suggestion); showToast('已采纳，请人工复核修改', 'success', 1500); }
    else showToast('该方式暂不支持自动采纳', 'info');
  }

  /* ---------- draft autosave ---------- */
  function scheduleDraft() {
    clearTimeout(state.draftTimer);
    state.draftTimer = setTimeout(saveDraftNow, 800);
  }
  function collectResult() {
    if (!state.renderer || !state.renderer.getResult) return {};
    var r = state.renderer.getResult() || {};
    var note = document.getElementById('ws-note');
    if (note && note.value.trim()) r.note = note.value.trim();
    return r;
  }
  async function saveDraftNow() {
    if (!state.queue.length) return;
    var item = state.queue[state.idx];
    if (!item) return;
    var r = collectResult();
    item.draft = r;
    try { await api.annotation.workspace.draft({ task_id: item.task_id, draft: r }); } catch (e) {}
  }

  /* ---------- submit / nav ---------- */
  async function submit() {
    if (!state.queue.length) return;
    var item = state.queue[state.idx];
    var result = collectResult();
    if (state.renderer && state.renderer.validate && !state.renderer.validate(result)) return;
    try {
      await api.annotation.workspace.submit({ task_id: item.task_id, annotation_result: result });
      showToast('已提交', 'success', 1200);
      // Reload current page from server (reflects the submitted item disappearing)
      await loadQueue(state.queueSkip);
    } catch (e) { showToast('提交失败: ' + e.message, 'error'); }
  }
  function nextItem() { if (state.idx < state.queue.length - 1) { saveDraftNow(); renderItem(state.idx + 1); } }
  function prevItem() { if (state.idx > 0) { saveDraftNow(); renderItem(state.idx - 1); } }

  /* ---------- batch ---------- */
  async function batchApply() {
    var ids = checkedTaskIds();
    if (!ids.length) return;
    var result = collectResult();
    var n = 0;
    for (var k = 0; k < ids.length; k++) {
      try { await api.annotation.workspace.draft({ task_id: ids[k], draft: result }); n++; } catch (e) {}
      var q = state.queue.filter(function (it) { return it.task_id === ids[k]; })[0];
      if (q) q.draft = result;
    }
    showToast('已把当前标注批量赋值到 ' + n + ' 条（存为草稿）', 'success');
  }

  /* ============================================================
     RENDERERS — each returns { getResult, setResult?, undo?, applyAI?, validate?, destroy? }
     ============================================================ */
  var RENDERERS = {};

  /* ---- shared: render text/media source into media pane ---- */
  function renderMediaSource(mediaEl, ctx, opts) {
    opts = opts || {};
    var sample = ctx.sample, modality = ctx.modality;
    if (modality === 'text') {
      var fields = orderedFields(sample);
      fields.forEach(function (f) {
        if (opts.only && opts.only.indexOf(f.key) < 0) return;
        var w = el('div', { class: 'mb-16' });
        w.appendChild(el('div', { class: 'ws-field-label', text: f.label + (f.role === 'question' ? '（问题）' : '') }));
        w.appendChild(el('div', { class: 'ws-media-text', text: typeof f.value === 'object' ? JSON.stringify(f.value) : String(f.value == null ? '' : f.value) }));
        mediaEl.appendChild(w);
      });
      return;
    }
    var url = mediaUrl(sample);
    if (modality === 'image') {
      var img = el('img', { class: 'ws-media-img', alt: sample.filename || '' });
      img.onerror = function () { mediaEl.appendChild(el('div', { class: 'text-sm text-red mt-8', text: '图片加载失败（可能数据集无文件）' })); };
      if (url) img.src = url;
      mediaEl.appendChild(img);
    } else if (modality === 'audio') {
      mediaEl.appendChild(buildAudioPane(url));
    } else if (modality === 'video') {
      mediaEl.appendChild(buildVideoPane(url).wrap);
    }
  }

  function buildAudioPane(url) {
    var wrap = el('div', {});
    var audio = el('audio', { controls: 'controls', style: 'width:100%' });
    if (url) audio.src = url;
    wrap.appendChild(audio);
    var ctl = el('div', { class: 'ws-mediactl mt-8' });
    ['0.5', '1', '1.5', '2'].forEach(function (r) {
      var b = el('button', { class: 'ws-tool-btn', text: r + 'x' });
      b.addEventListener('click', function () { audio.playbackRate = parseFloat(r); });
      ctl.appendChild(b);
    });
    wrap.appendChild(ctl);
    wrap._audio = audio;
    return wrap;
  }

  function buildVideoPane(url) {
    var wrap = el('div', {});
    var video = el('video', { controls: 'controls', class: 'ws-media-img', style: 'background:#000' });
    if (url) video.src = url;
    wrap.appendChild(video);
    var ctl = el('div', { class: 'ws-mediactl mt-8' });
    var back = el('button', { class: 'ws-tool-btn', text: '⏪ -1帧' });
    var fwd = el('button', { class: 'ws-tool-btn', text: '+1帧 ⏩' });
    back.addEventListener('click', function () { video.currentTime = Math.max(0, video.currentTime - 1 / 25); });
    fwd.addEventListener('click', function () { video.currentTime = Math.min(video.duration || 0, video.currentTime + 1 / 25); });
    ctl.appendChild(back); ctl.appendChild(fwd);
    ['0.5', '1', '1.5', '2'].forEach(function (r) {
      var b = el('button', { class: 'ws-tool-btn', text: r + 'x' });
      b.addEventListener('click', function () { video.playbackRate = parseFloat(r); });
      ctl.appendChild(b);
    });
    wrap.appendChild(ctl);
    return { wrap: wrap, video: video };
  }

  function batchButton(label) {
    var b = el('button', { class: 'btn btn-sm btn-secondary mt-8', text: label || '批量赋值到选中项' });
    b.addEventListener('click', batchApply);
    return b;
  }

  /* ---- LABEL (标签勾选) ---- */
  RENDERERS.label = function (mediaEl, methodEl, ctx) {
    renderMediaSource(mediaEl, ctx, {});
    var cfg = ctx.config, labels = ctx.labels;
    var multi = cfg.rule === 'multi';
    var maxSel = cfg.max_select || null;
    var selected = [];
    var history = [];

    methodEl.appendChild(el('div', { class: 'ws-field-label', text: '选择标签' + (multi ? '（多选）' : '（单选）') + (cfg.required === 'yes' ? ' *' : '') }));
    var palette = el('div', { class: 'mb-8' });
    if (!labels.length) palette.appendChild(el('div', { class: 'text-sm text-secondary', text: '（未配置标签，请在参数配置中设置标签来源）' }));
    labels.forEach(function (lb, i) {
      var tag = el('span', { class: 'ws-label-tag' });
      tag.appendChild(el('span', { class: 'ws-label-dot', style: 'background:' + (lb.color || '#666') }));
      tag.appendChild(document.createTextNode(lb.name));
      if (lb.key) tag.appendChild(el('span', { class: 'ws-label-key', text: lb.key }));
      tag.addEventListener('click', function () { toggle(lb.name, tag, lb.color); });
      tag.dataset.name = lb.name;
      palette.appendChild(tag);
    });
    methodEl.appendChild(palette);
    methodEl.appendChild(el('div', { class: 'flex gap-8', html: '' }));
    var clearBtn = el('button', { class: 'btn btn-sm btn-ghost', text: '清空勾选' });
    clearBtn.addEventListener('click', function () { selected = []; sync(); ctx.onChange(); });
    methodEl.appendChild(clearBtn);
    methodEl.appendChild(batchButton());

    function toggle(name, tag, color) {
      history.push(selected.slice());
      var i = selected.indexOf(name);
      if (i >= 0) selected.splice(i, 1);
      else {
        if (!multi) selected = [name];
        else {
          if (maxSel && selected.length >= maxSel) { showToast('最多可选 ' + maxSel + ' 个标签', 'error', 1500); return; }
          selected.push(name);
        }
      }
      sync(); ctx.onChange();
    }
    function sync() {
      palette.querySelectorAll('.ws-label-tag').forEach(function (t) {
        var on = selected.indexOf(t.dataset.name) >= 0;
        t.classList.toggle('selected', on);
        var lb = labels.filter(function (x) { return x.name === t.dataset.name; })[0];
        t.style.background = on && lb ? lb.color : '';
        t.style.borderColor = on && lb ? lb.color : '';
      });
    }
    return {
      getResult: function () { return { type: 'label', labels: selected.slice() }; },
      setResult: function (d) { if (d && d.labels) { selected = d.labels.slice(); sync(); } },
      undo: function () { if (history.length) { selected = history.pop(); sync(); ctx.onChange(); } },
      applyAI: function (s) { if (s && s.labels) { selected = s.labels.filter(Boolean); sync(); ctx.onChange(); } },
      validate: function (r) { if (cfg.required === 'yes' && !(r.labels || []).length) { showToast('该任务标签为必填', 'error'); return false; } return true; }
    };
  };

  /* ---- SCORE (打分) ---- */
  RENDERERS.score = function (mediaEl, methodEl, ctx) {
    renderMediaSource(mediaEl, ctx, {});
    var cfg = ctx.config;
    var dims = cfg.dimensions || [{ name: '评分' }];
    var scale = cfg.scale || [{ label: '1' }, { label: '2' }, { label: '3' }];
    var numeric = scale.map(function (s) { return parseFloat(s.label); });
    var nmin = Math.min.apply(null, numeric.filter(function (n) { return !isNaN(n); }));
    var nmax = Math.max.apply(null, numeric.filter(function (n) { return !isNaN(n); }));
    var hasNumeric = isFinite(nmin) && isFinite(nmax);

    // targets: text → each answer; other → single media
    var targets;
    if (ctx.modality === 'text') {
      targets = answersOf(ctx.sample).map(function (a) { return { key: a.key, label: a.label }; });
      if (!targets.length) targets = [{ key: 'sample', label: '内容' }];
    } else { targets = [{ key: 'media', label: '媒体' }]; }

    var values = {}; // key -> {dim: value}
    var history = [];

    targets.forEach(function (t) {
      values[t.key] = {};
      var block = el('div', { class: 'ws-score-block' });
      block.appendChild(el('div', { class: 'font-medium mb-8', text: '为「' + t.label + '」打分' }));
      dims.forEach(function (d) {
        var row = el('div', { class: 'ws-score-dim' });
        row.appendChild(el('span', { class: 'ws-score-dim-name', text: d.name }));
        scale.forEach(function (s) {
          var b = el('button', { class: 'ws-score-btn', text: s.label });
          b.addEventListener('click', function () { setVal(t.key, d.name, s.label, row); });
          b.dataset.dim = d.name; b.dataset.val = s.label;
          row.appendChild(b);
        });
        if (hasNumeric) {
          var custom = el('input', { class: 'form-input ws-score-custom', type: 'number', placeholder: nmin + '~' + nmax });
          custom.min = nmin; custom.max = nmax;
          custom.addEventListener('change', function () {
            var v = parseFloat(custom.value);
            if (isNaN(v)) return;
            if (v < nmin || v > nmax) { showToast('分数超出范围 (' + nmin + '~' + nmax + ')', 'error'); custom.value = ''; return; }
            setVal(t.key, d.name, String(v), row);
          });
          row.appendChild(custom);
        }
        block.appendChild(row);
      });
      methodEl.appendChild(block);
    });
    methodEl.appendChild(batchButton('批量统一打分到选中项'));

    function setVal(tkey, dim, val, row) {
      history.push(JSON.parse(JSON.stringify(values)));
      values[tkey][dim] = val;
      if (row) row.querySelectorAll('.ws-score-btn').forEach(function (b) { b.classList.toggle('active', b.dataset.val === String(val)); });
      ctx.onChange();
    }
    function syncUI() {
      methodEl.querySelectorAll('.ws-score-block').forEach(function (block, ti) {
        var tkey = targets[ti].key;
        block.querySelectorAll('.ws-score-dim').forEach(function (row) {
          var dim = row.querySelector('.ws-score-btn') ? row.querySelector('.ws-score-btn').dataset.dim : null;
          var v = values[tkey] && values[tkey][dim];
          row.querySelectorAll('.ws-score-btn').forEach(function (b) { b.classList.toggle('active', v != null && b.dataset.val === String(v)); });
        });
      });
    }
    return {
      getResult: function () { return { type: 'score', scores: values, targets: targets }; },
      setResult: function (d) { if (d && d.scores) { values = d.scores; syncUI(); } },
      undo: function () { if (history.length) { values = history.pop(); syncUI(); ctx.onChange(); } },
      applyAI: function (s) {
        if (s && s.scores) { targets.forEach(function (t) { values[t.key] = Object.assign({}, s.scores); }); syncUI(); ctx.onChange(); }
      }
    };
  };

  /* ---- HANDWRITE (手写) ---- */
  RENDERERS.handwrite = function (mediaEl, methodEl, ctx) {
    var cfg = ctx.config, sample = ctx.sample;
    var inputs = {};
    var history = [];
    if (ctx.modality === 'text') {
      renderMediaSource(mediaEl, ctx, {});
      var editable = cfg.editable_fields && cfg.editable_fields.length ? cfg.editable_fields : null;
      var fields = editable || answersOf(sample).map(function (a) { return a.key; });
      if (!fields.length) fields = ['answer'];
      fields.forEach(function (fk) {
        var w = el('div', { class: 'mb-12' });
        w.appendChild(el('div', { class: 'ws-field-label', text: '编辑：' + fieldLabel(fk) }));
        var ta = el('textarea', { class: 'form-textarea', rows: '4' });
        if (cfg.prefill_original === 'yes' && fk in sample) ta.value = String(sample[fk] == null ? '' : sample[fk]);
        ta.addEventListener('input', function () { ctx.onChange(); });
        ta.dataset.field = fk;
        inputs[fk] = ta;
        w.appendChild(ta);
        methodEl.appendChild(w);
      });
    } else {
      renderMediaSource(mediaEl, ctx, {});
      var original = sample.text || sample.caption || sample.transcript || '';
      if (cfg.import_text === 'yes' && original) {
        var ow = el('div', { class: 'mb-12' });
        ow.appendChild(el('div', { class: 'ws-field-label', text: '原文（锁定）' }));
        ow.appendChild(el('div', { class: 'ws-media-text', text: String(original) }));
        methodEl.appendChild(ow);
      }
      var ew = el('div', { class: 'mb-12' });
      ew.appendChild(el('div', { class: 'ws-field-label', text: '编辑答案' }));
      var ta2 = el('textarea', { class: 'form-textarea', rows: '5', placeholder: '手动输入 / 修改…' });
      if (cfg.import_text === 'yes' && original) ta2.value = String(original);
      ta2.addEventListener('input', function () { ctx.onChange(); });
      inputs['text'] = ta2;
      ew.appendChild(ta2);
      methodEl.appendChild(ew);
    }
    var clearBtn = el('button', { class: 'btn btn-sm btn-ghost', text: '一键清空输入' });
    clearBtn.addEventListener('click', function () { snapshot(); Object.keys(inputs).forEach(function (k) { inputs[k].value = ''; }); ctx.onChange(); });
    methodEl.appendChild(clearBtn);

    function snapshot() { var s = {}; Object.keys(inputs).forEach(function (k) { s[k] = inputs[k].value; }); history.push(s); }
    return {
      getResult: function () {
        var fields = {}; Object.keys(inputs).forEach(function (k) { fields[k] = inputs[k].value; });
        return { type: 'handwrite', fields: fields, text: inputs.text ? inputs.text.value : undefined };
      },
      setResult: function (d) {
        if (!d) return;
        if (d.fields) Object.keys(d.fields).forEach(function (k) { if (inputs[k]) inputs[k].value = d.fields[k]; });
        else if (d.text && inputs.text) inputs.text.value = d.text;
      },
      undo: function () { if (history.length) { var s = history.pop(); Object.keys(s).forEach(function (k) { if (inputs[k]) inputs[k].value = s[k]; }); ctx.onChange(); } },
      applyAI: function (s) { snapshot(); if (s && s.text != null) { var first = inputs.text || inputs[Object.keys(inputs)[0]]; if (first) first.value = s.text; ctx.onChange(); } }
    };
  };

  /* ---- RANK (排序 / 选最佳) ---- */
  RENDERERS.rank = function (mediaEl, methodEl, ctx) {
    var cfg = ctx.config, sample = ctx.sample;
    var qKey = cfg.question_field;
    if (qKey && qKey in sample) {
      mediaEl.appendChild(el('div', { class: 'ws-field-label', text: '问题' }));
      mediaEl.appendChild(el('div', { class: 'ws-media-text mb-16', text: String(sample[qKey]) }));
    }
    var answers = answersOf(sample).filter(function (a) { return a.key !== qKey; });
    if (!answers.length) answers = orderedFields(sample);
    var order = answers.map(function (a) { return a.key; });
    var initial = order.slice();
    var best = null;
    var mode = cfg.mode || 'best';
    var history = [];

    methodEl.appendChild(el('div', { class: 'ws-field-label', text: mode === 'rank' ? '拖拽排序（上为优）' : '选择最佳答案' }));
    var list = el('div', { id: 'rank-list' });
    methodEl.appendChild(list);
    renderList();

    if (mode === 'rank') {
      var resetBtn = el('button', { class: 'btn btn-sm btn-ghost mt-8', text: '还原初始排序' });
      resetBtn.addEventListener('click', function () { history.push(order.slice()); order = initial.slice(); renderList(); ctx.onChange(); });
      methodEl.appendChild(resetBtn);
    }
    methodEl.appendChild(batchButton());

    function renderList() {
      list.innerHTML = '';
      order.forEach(function (key, i) {
        var a = answers.filter(function (x) { return x.key === key; })[0] || { label: key, value: sample[key] };
        var item = el('div', { class: 'ws-rank-item', draggable: mode === 'rank' ? 'true' : 'false' });
        item.dataset.key = key;
        if (mode === 'rank') item.appendChild(el('span', { class: 'ws-rank-handle', text: '⠿' }));
        item.appendChild(el('span', { class: 'ws-rank-num', text: mode === 'rank' ? (i + 1) : '' }));
        if (mode === 'best') {
          var radio = el('input', { type: 'radio', name: 'best' });
          radio.checked = best === key;
          radio.addEventListener('change', function () { history.push(best); best = key; renderList(); ctx.onChange(); });
          item.appendChild(radio);
        }
        var body = el('div', { style: 'flex:1' });
        body.appendChild(el('div', { class: 'font-medium', text: a.label }));
        body.appendChild(el('div', { class: 'text-sm text-secondary', text: String(a.value == null ? '' : a.value).substring(0, 200) }));
        item.appendChild(body);
        if (best === key && mode === 'best') item.style.borderColor = 'var(--red)';
        if (mode === 'rank') addDrag(item);
        list.appendChild(item);
      });
    }
    var dragKey = null;
    function addDrag(item) {
      item.addEventListener('dragstart', function () { dragKey = item.dataset.key; item.classList.add('dragging'); });
      item.addEventListener('dragend', function () { item.classList.remove('dragging'); });
      item.addEventListener('dragover', function (e) { e.preventDefault(); });
      item.addEventListener('drop', function (e) {
        e.preventDefault();
        var from = order.indexOf(dragKey), to = order.indexOf(item.dataset.key);
        if (from < 0 || to < 0 || from === to) return;
        history.push(order.slice());
        order.splice(to, 0, order.splice(from, 1)[0]);
        renderList(); ctx.onChange();
      });
    }
    return {
      getResult: function () { return { type: 'rank', mode: mode, order: order.slice(), best: best }; },
      setResult: function (d) { if (!d) return; if (d.order) order = d.order.slice(); if (d.best) best = d.best; renderList(); },
      undo: function () { if (history.length) { var h = history.pop(); if (mode === 'rank') order = h; else best = h; renderList(); ctx.onChange(); } },
      applyAI: function () { showToast('排序类暂不支持 AI 自动采纳', 'info'); }
    };
  };

  /* ---- BBOX2D (image boxes) — defined in canvas section below ---- */
  RENDERERS.bbox2d = function (mediaEl, methodEl, ctx) { return BoxRenderer(mediaEl, methodEl, ctx, 'image'); };
  RENDERERS.frame = function (mediaEl, methodEl, ctx) { return FrameRenderer(mediaEl, methodEl, ctx); };

  /* ---- point cloud delegates to annotation-3d.js (loaded on demand) ---- */
  RENDERERS.cuboid3d = function (mediaEl, methodEl, ctx) { return PointCloudRenderer(mediaEl, methodEl, ctx, false); };
  RENDERERS.tracking3d = function (mediaEl, methodEl, ctx) { return PointCloudRenderer(mediaEl, methodEl, ctx, true); };

  // BoxRenderer / FrameRenderer / PointCloudRenderer are attached by the
  // canvas + 3d modules below (same file for 2D, annotation-3d.js for 3D).
  var BoxRenderer = function () { return { getResult: function () { return {}; } }; };
  var FrameRenderer = function () { return { getResult: function () { return {}; } }; };
  var PointCloudRenderer = function (mediaEl, methodEl) {
    mediaEl.innerHTML = '<div class="text-sm text-secondary" style="padding:40px">点云模块加载中…</div>';
    if (window.WS3D && window.WS3D.createRenderer) return window.WS3D.createRenderer(mediaEl, methodEl, arguments[2], arguments[3]);
    return { getResult: function () { return { type: 'point_cloud', boxes: [] }; } };
  };

  function setBoxRenderer(fn) { BoxRenderer = fn; }
  function setFrameRenderer(fn) { FrameRenderer = fn; }
  function setPointCloudRenderer(fn) { PointCloudRenderer = fn; }

  /* ---------- keyboard ---------- */
  document.addEventListener('keydown', function (e) {
    var tag = document.activeElement.tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') {
      if (e.ctrlKey && e.key === 'Enter') { e.preventDefault(); submit(); }
      return;
    }
    if (e.ctrlKey && e.key === 'Enter') { e.preventDefault(); submit(); return; }
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === 'ArrowLeft') prevItem();
    else if (e.key === 'ArrowRight') nextItem();
  });

  return {
    init: init, nextItem: nextItem, prevItem: prevItem, submit: submit, batchApply: batchApply,
    setBoxRenderer: setBoxRenderer, setFrameRenderer: setFrameRenderer, setPointCloudRenderer: setPointCloudRenderer,
    _state: state, _el: el
  };
})();

window.WS = WS;
