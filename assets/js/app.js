/* ============================================
   TAGCAST — Shared Application Logic
   ============================================ */

var TagCast = (function() {
  'use strict';

  var NAV_SECTIONS = [
    {
      title: '概览',
      items: [
        { id: 'dashboard', label: '工作台', icon: 'grid', href: '/pages/dashboard.html' },
      ]
    },
    {
      title: '数据',
      items: [
        { id: 'data-list', label: '数据管理', icon: 'database', href: '/pages/data/list.html' },
        { id: 'data-create', label: '创建数据集', icon: 'plus-circle', href: '/pages/data/create.html', hidden: true },
        { id: 'data-detail', label: '数据集详情', icon: 'file-text', href: '/pages/data/detail.html', hidden: true },
      ]
    },
    {
      title: '标注',
      items: [
        { id: 'annotation-projects', label: '标注项目', icon: 'tag', href: '/pages/annotation/projects.html' },
        { id: 'annotation-tasks', label: '标注任务', icon: 'clipboard', href: '/pages/annotation/my-tasks.html' },
        { id: 'annotation-workspace', label: '标注工作区', icon: 'edit-3', href: '/pages/annotation/workspace.html', hidden: true },
        { id: 'annotation-detail', label: '项目详情', icon: 'file-text', href: '/pages/annotation/project-detail.html', hidden: true },
        { id: 'annotation-review', label: '质检', icon: 'check-circle', href: '/pages/annotation/review.html', hidden: true },
        { id: 'annotation-labels', label: '标签库', icon: 'layout', href: '/pages/annotation/labels.html' },
      ]
    },
    {
      title: '训练',
      items: [
        { id: 'training-tasks', label: '训练任务', icon: 'cpu', href: '/pages/training/tasks.html', comingSoon: true },
      ]
    },
    {
      title: '评测',
      items: [
        { id: 'eval-tasks', label: '评测任务', icon: 'bar-chart-2', href: '/pages/evaluation/tasks.html' },
        { id: 'eval-report', label: '评测报告', icon: 'file-text', href: '/pages/evaluation/report.html', hidden: true },
        { id: 'eval-compare', label: '模型对比', icon: 'git-merge', href: '/pages/evaluation/compare.html' },
      ]
    },
    {
      title: '系统',
      items: [
        { id: 'sys-team', label: '团队管理', icon: 'users', href: '/pages/system/team.html' },
        { id: 'sys-logs', label: '操作日志', icon: 'list', href: '/pages/system/logs.html' },
        { id: 'sys-settings', label: '系统设置', icon: 'settings', href: '/pages/system/settings.html' },
      ]
    }
  ];

  var ICONS = {
    grid: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/></svg>',
    database: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"/><path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/></svg>',
    'plus-circle': '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="16"/><line x1="8" y1="12" x2="16" y2="12"/></svg>',
    'file-text': '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/></svg>',
    tag: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z"/><line x1="7" y1="7" x2="7.01" y2="7"/></svg>',
    'edit-3': '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"/><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"/></svg>',
    clipboard: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/><rect x="8" y="2" width="8" height="4" rx="1" ry="1"/><path d="M9 14l2 2 4-4"/></svg>',
    'check-circle': '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg>',
    layout: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"/><line x1="3" y1="9" x2="21" y2="9"/><line x1="9" y1="21" x2="9" y2="9"/></svg>',
    cpu: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="4" width="16" height="16" rx="2" ry="2"/><rect x="9" y="9" width="6" height="6"/><line x1="9" y1="1" x2="9" y2="4"/><line x1="15" y1="1" x2="15" y2="4"/><line x1="9" y1="20" x2="9" y2="23"/><line x1="15" y1="20" x2="15" y2="23"/><line x1="20" y1="9" x2="23" y2="9"/><line x1="20" y1="14" x2="23" y2="14"/><line x1="1" y1="9" x2="4" y2="9"/><line x1="1" y1="14" x2="4" y2="14"/></svg>',
    activity: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/></svg>',
    box: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/><polyline points="3.27 6.96 12 12.01 20.73 6.96"/><line x1="12" y1="22.08" x2="12" y2="12"/></svg>',
    'bar-chart-2': '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/></svg>',
    'git-merge': '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="18" cy="18" r="3"/><circle cx="6" cy="6" r="3"/><path d="M6 21V9a9 9 0 0 0 9 9"/></svg>',
    users: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>',
    list: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="8" y1="6" x2="21" y2="6"/><line x1="8" y1="12" x2="21" y2="12"/><line x1="8" y1="18" x2="21" y2="18"/><line x1="3" y1="6" x2="3.01" y2="6"/><line x1="3" y1="12" x2="3.01" y2="12"/><line x1="3" y1="18" x2="3.01" y2="18"/></svg>',
    settings: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>',
    search: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>',
    bell: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/></svg>',
    menu: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="3" y1="12" x2="21" y2="12"/><line x1="3" y1="6" x2="21" y2="6"/><line x1="3" y1="18" x2="21" y2="18"/></svg>',
  };

  function icon(name) {
    return ICONS[name] || '';
  }

  function getBasePath() {
    var path = decodeURIComponent(window.location.pathname).replace(/\\/g, '/');
    var match = path.match(/\/pages\//);
    if (match) {
      var afterPages = path.substring(path.indexOf('/pages/') + 7);
      var depth = afterPages.split('/').filter(Boolean).length;
      return '../'.repeat(depth);
    }
    return './';
  }

  function resolveHref(href) {
    if (href === '/') return getBasePath();
    return getBasePath() + href.replace(/^\//, '');
  }

  function renderSidebar(activeId) {
    var sidebar = document.createElement('aside');
    sidebar.className = 'sidebar';
    sidebar.id = 'sidebar';

    var html = '<div class="sidebar-brand">' +
      '<a href="' + resolveHref('/') + '" class="sidebar-brand-link">' +
        '<img class="logo" src="' + resolveHref('/assets/images/logo.svg') + '" alt="TagCast">' +
        '<div>' +
          '<div class="brand-name">TagCast</div>' +
          '<div class="brand-sub">标铸</div>' +
        '</div>' +
      '</a></div><nav class="sidebar-nav">';

    NAV_SECTIONS.forEach(function(section) {
      html += '<div class="nav-section"><div class="nav-section-title">' + section.title + '</div></div>';
      section.items.forEach(function(item) {
        if (item.hidden) return;
        var isActive = item.id === activeId;
        var extraClass = item.comingSoon ? ' nav-item-disabled' : '';
        html += '<a class="nav-item ' + (isActive ? 'active' : '') + extraClass + '" href="' + (item.comingSoon ? 'javascript:void(0)' : resolveHref(item.href)) + '"' + (item.comingSoon ? ' onclick="TagCast.showToast(\'训练模块即将推出\',\'info\')"' : '') + '>' +
          '<span class="nav-icon">' + icon(item.icon) + '</span>' +
          item.label +
          (item.comingSoon ? '<span class="nav-badge" style="font-size:10px;opacity:.6">即将推出</span>' : '') +
          (item.badge ? '<span class="nav-badge">' + item.badge + '</span>' : '') +
        '</a>';
      });
    });

    var cachedUser = null;
    try { cachedUser = JSON.parse(localStorage.getItem('df_user')); } catch(e) {}
    var displayName = cachedUser ? cachedUser.username : '...';
    var displayRole = '...';
    if (cachedUser) {
      var roleMap = { super_admin:'超级管理员', admin:'管理员', algorithm_engineer:'算法工程师', annotator:'标注员', reviewer:'审核员', project_manager:'项目经理' };
      displayRole = roleMap[cachedUser.role] || cachedUser.role;
    }
    var displayInitials = cachedUser ? (cachedUser.username || '').substring(0,2).toUpperCase() : '??';

    html += '</nav>' +
      '<div class="sidebar-footer">' +
        '<div class="user-avatar">' + displayInitials + '</div>' +
        '<div class="user-info">' +
          '<div class="user-name">' + displayName + '</div>' +
          '<div class="user-role">' + displayRole + '</div>' +
        '</div>' +
        '<div class="sidebar-logout" onclick="Auth.logout()" title="退出登录" style="cursor:pointer;margin-left:auto;padding:4px 8px;font-size:12px;color:var(--text-secondary)">' +
          '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/></svg>' +
        '</div>' +
      '</div>';

    sidebar.innerHTML = html;
    return sidebar;
  }

  function renderTopbar(breadcrumbs) {
    var topbar = document.createElement('header');
    topbar.className = 'topbar';

    var crumbHtml = breadcrumbs.map(function(c, i) {
      if (i === breadcrumbs.length - 1) return '<span class="current">' + c.label + '</span>';
      return '<a href="' + (c.href ? resolveHref(c.href) : '#') + '">' + c.label + '</a><span class="separator">/</span>';
    }).join('');

    var now = new Date();
    var timeStr = now.toLocaleString('zh-CN', { month:'2-digit', day:'2-digit', year:'numeric', hour:'2-digit', minute:'2-digit', hour12:false });

    topbar.innerHTML =
      '<div class="mobile-toggle" onclick="toggleSidebar()">' + icon('menu') + '</div>' +
      '<div class="breadcrumb">' + crumbHtml + '</div>' +
      '<div class="topbar-right">' +
        '<div class="topbar-status" role="status">系统正常</div>' +
        '<div class="topbar-time" aria-label="当前时间">' + timeStr + '</div>' +
        '<div class="topbar-search" role="search">' + icon('search') + '<input type="text" placeholder="搜索项目、数据集、模型..." aria-label="全局搜索"></div>' +
        '<div class="topbar-notif-wrap" style="position:relative">' +
          '<div class="topbar-icon-btn" role="button" aria-label="通知" tabindex="0" id="notif-bell">' + icon('bell') + '<span class="notif-dot" id="notif-dot" style="display:none" aria-hidden="true"></span></div>' +
          '<div class="notif-dropdown" id="notif-dropdown" style="display:none;position:absolute;right:0;top:100%;width:320px;max-height:400px;overflow:auto;background:var(--white);border:1px solid var(--border);box-shadow:var(--shadow-lg);z-index:100;border-radius:8px">' +
            '<div style="display:flex;justify-content:space-between;align-items:center;padding:12px 16px;border-bottom:1px solid var(--border)">' +
              '<span style="font-weight:700;font-size:.9rem">通知</span>' +
              '<button class="btn btn-sm btn-ghost" id="notif-read-all" style="font-size:.75rem">全部已读</button>' +
            '</div>' +
            '<div id="notif-list" style="padding:0"><div style="padding:20px;text-align:center;color:var(--text-secondary);font-size:.85rem">加载中...</div></div>' +
          '</div>' +
        '</div>' +
        '<div class="theme-toggle" onclick="toggleTheme()" title="切换暗黑模式" role="button" aria-label="切换暗黑模式" tabindex="0">' +
          '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>' +
        '</div>' +
      '</div>';

    return topbar;
  }

  function initAdminLayout(activeId, breadcrumbs) {
    var app = document.querySelector('.app-layout');
    if (!app) return;

    // Add skip-to-content link for keyboard/screen-reader users
    var skipLink = document.createElement('a');
    skipLink.href = '#main-content';
    skipLink.className = 'skip-link';
    skipLink.textContent = '跳转到主要内容';
    document.body.insertBefore(skipLink, document.body.firstChild);

    var sidebar = renderSidebar(activeId);
    sidebar.setAttribute('role', 'navigation');
    sidebar.setAttribute('aria-label', '主导航');

    var overlay = document.createElement('div');
    overlay.className = 'sidebar-overlay';
    overlay.addEventListener('click', function() {
      sidebar.classList.remove('open');
      overlay.classList.remove('open');
    });

    var mainContent = document.createElement('div');
    mainContent.className = 'main-content';
    mainContent.id = 'main-content';
    mainContent.setAttribute('role', 'main');

    var topbar = renderTopbar(breadcrumbs);
    topbar.setAttribute('role', 'banner');
    mainContent.appendChild(topbar);

    var pageContent = document.querySelector('.page');
    if (pageContent) {
      pageContent.parentNode.removeChild(pageContent);
      mainContent.appendChild(pageContent);
    }

    app.innerHTML = '';
    app.appendChild(sidebar);
    app.appendChild(overlay);
    app.appendChild(mainContent);

    updatePageTitle(breadcrumbs);
    setTimeout(initGlobalSearch, 0);
    setTimeout(initNotifications, 0);
    initSelectAll();
  }

  function initSelectAll() {
    document.querySelectorAll('.data-table').forEach(function(table) {
      var headerCb = table.querySelector('thead .row-checkbox');
      if (!headerCb) return;
      var bodyCbs = table.querySelectorAll('tbody .row-checkbox');

      headerCb.addEventListener('change', function() {
        var checked = headerCb.checked;
        bodyCbs.forEach(function(cb) { cb.checked = checked; });
      });

      bodyCbs.forEach(function(cb) {
        cb.addEventListener('change', function() {
          var total = bodyCbs.length;
          var checkedCount = table.querySelectorAll('tbody .row-checkbox:checked').length;
          headerCb.checked = checkedCount === total;
          headerCb.indeterminate = checkedCount > 0 && checkedCount < total;
        });
      });
    });
  }

  function toggleSidebar() {
    var sidebar = document.getElementById('sidebar');
    var overlay = document.querySelector('.sidebar-overlay');
    if (sidebar) {
      sidebar.classList.toggle('open');
      if (overlay) overlay.classList.toggle('open');
    }
  }

  function initTabs() {
    document.querySelectorAll('[data-tabs]').forEach(function(container) {
      var tabs = container.querySelectorAll('.tab, .filter-tab');
      var panels = document.querySelectorAll('[data-tab-panel]');
      tabs.forEach(function(tab) {
        tab.addEventListener('click', function() {
          tabs.forEach(function(t) { t.classList.remove('active'); });
          tab.classList.add('active');
          var target = tab.dataset.target;
          if (target && panels.length) {
            panels.forEach(function(p) {
              p.style.display = p.dataset.tabPanel === target ? '' : 'none';
            });
          }
        });
      });
    });
  }

  function openModal(id) {
    var m = document.getElementById(id);
    if (m) m.classList.add('open');
  }

  function closeModal(id) {
    var m = document.getElementById(id);
    if (m) m.classList.remove('open');
  }

  function showToast(message, type, duration) {
    type = type || 'success';
    duration = duration || 3000;
    var container = document.querySelector('.toast-container');
    if (!container) {
      container = document.createElement('div');
      container.className = 'toast-container';
      document.body.appendChild(container);
    }
    var toast = document.createElement('div');
    toast.className = 'toast ' + type;
    toast.setAttribute('role', 'alert');
    toast.setAttribute('aria-live', 'assertive');
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(function() {
      toast.style.opacity = '0';
      toast.style.transform = 'translateX(100%)';
      toast.style.transition = '300ms ease';
      setTimeout(function() { toast.remove(); }, 300);
    }, duration);
  }

  function formatNumber(n) {
    if (n >= 1000000) return (n / 1000000).toFixed(1) + 'M';
    if (n >= 1000) return (n / 1000).toFixed(1) + 'K';
    return n.toString();
  }

  // Server timestamps are UTC but often lack a timezone marker (e.g.
  // "2026-06-02T19:47:19"). The browser would parse those as *local* time,
  // showing the wrong time. Append 'Z' so they're parsed as UTC, then display
  // in the user's local timezone.
  function parseServerDate(ts) {
    if (!ts) return null;
    var s = String(ts);
    if (!/[zZ]$|[+-]\d{2}:?\d{2}$/.test(s)) s += 'Z';
    var d = new Date(s);
    return isNaN(d.getTime()) ? null : d;
  }
  function formatDate(ts) {
    var d = parseServerDate(ts);
    return d ? d.toLocaleDateString('zh-CN') : '';
  }
  function formatDateTime(ts) {
    var d = parseServerDate(ts);
    return d ? d.toLocaleString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }) : '';
  }

  function withLoading(btn, asyncFn) {
    if (btn.disabled) return;
    var originalText = btn.textContent;
    btn.disabled = true;
    btn.classList.add('btn-loading');
    btn.textContent = '处理中...';
    var done = function() {
      btn.disabled = false;
      btn.classList.remove('btn-loading');
      btn.textContent = originalText;
    };
    try {
      var result = asyncFn();
      if (result && typeof result.then === 'function') {
        result.then(done, done);
      } else {
        setTimeout(done, 1500);
      }
    } catch (e) {
      done();
    }
  }

  function confirmAction(message, onConfirm) {
    var overlay = document.getElementById('confirm-dialog');
    if (!overlay) {
      overlay = document.createElement('div');
      overlay.id = 'confirm-dialog';
      overlay.className = 'modal-overlay';
      overlay.innerHTML =
        '<div class="modal modal-confirm" role="dialog" aria-modal="true" aria-labelledby="confirm-title">' +
          '<div class="modal-header">' +
            '<h3 id="confirm-title">确认操作</h3>' +
            '<div class="modal-close" onclick="closeModal(\'confirm-dialog\')" role="button" aria-label="关闭" tabindex="0">×</div>' +
          '</div>' +
          '<div class="modal-body"><p class="confirm-message"></p></div>' +
          '<div class="modal-footer">' +
            '<button class="btn btn-secondary confirm-cancel">取消</button>' +
            '<button class="btn btn-danger confirm-ok">确认</button>' +
          '</div>' +
        '</div>';
      document.body.appendChild(overlay);
    }
    overlay.querySelector('.confirm-message').textContent = message;
    overlay.classList.add('open');
    var okBtn = overlay.querySelector('.confirm-ok');
    var cancelBtn = overlay.querySelector('.confirm-cancel');
    var cleanup = function() {
      overlay.classList.remove('open');
      okBtn.replaceWith(okBtn.cloneNode(true));
      cancelBtn.replaceWith(cancelBtn.cloneNode(true));
    };
    overlay.querySelector('.confirm-cancel').addEventListener('click', cleanup);
    overlay.querySelector('.confirm-ok').addEventListener('click', function() {
      cleanup();
      onConfirm();
    });
  }

  function initNotifications() {
    var bell = document.getElementById('notif-bell');
    var dropdown = document.getElementById('notif-dropdown');
    var dot = document.getElementById('notif-dot');
    if (!bell || !dropdown) return;

    var isOpen = false;

    bell.addEventListener('click', function(e) {
      e.stopPropagation();
      isOpen = !isOpen;
      dropdown.style.display = isOpen ? 'block' : 'none';
      if (isOpen) loadNotifications();
    });

    document.addEventListener('click', function(e) {
      if (isOpen && !dropdown.contains(e.target) && e.target !== bell) {
        isOpen = false;
        dropdown.style.display = 'none';
      }
    });

    var readAllBtn = document.getElementById('notif-read-all');
    if (readAllBtn) {
      readAllBtn.addEventListener('click', async function() {
        try {
          if (typeof api !== 'undefined') await api.system.markAllNotificationsRead();
          loadNotifications();
        } catch(e) {}
      });
    }

    async function loadNotifications() {
      var list = document.getElementById('notif-list');
      if (!list || typeof api === 'undefined') return;
      try {
        var res = await api.system.notifications({ limit: 10 });
        var items = Array.isArray(res) ? res : (res.items || []);
        var unread = items.filter(function(n) { return !n.is_read; }).length;
        if (dot) dot.style.display = unread > 0 ? '' : 'none';

        if (!items.length) {
          list.innerHTML = '<div style="padding:30px;text-align:center;color:var(--text-secondary);font-size:.85rem">暂无通知</div>';
          return;
        }
        list.innerHTML = '';
        items.forEach(function(n) {
          var item = document.createElement('div');
          item.style.cssText = 'padding:10px 16px;border-bottom:1px solid var(--border);cursor:pointer;font-size:.85rem' + (!n.is_read ? ';background:var(--gray-50)' : '');
          item.innerHTML =
            '<div style="font-weight:' + (n.is_read ? '400' : '600') + '">' + (n.title || '通知') + '</div>' +
            '<div style="font-size:.78rem;color:var(--text-secondary);margin-top:2px">' + (n.content || '').substring(0, 60) + '</div>' +
            '<div style="font-size:.7rem;color:var(--text-secondary);margin-top:2px">' + (typeof formatDateTime === 'function' ? formatDateTime(n.created_at) : (n.created_at || '')) + '</div>';
          item.addEventListener('click', async function() {
            if (!n.is_read) {
              try { await api.system.markNotificationRead(n.id); n.is_read = true; item.style.background = ''; item.querySelector('div').style.fontWeight = '400'; } catch(e) {}
            }
            if (n.link) window.location.href = n.link;
          });
          list.appendChild(item);
        });
      } catch(e) {
        list.innerHTML = '<div style="padding:20px;text-align:center;color:var(--text-secondary);font-size:.85rem">加载失败</div>';
      }
    }

    // Initial check for unread count (don't load full list)
    setTimeout(async function() {
      try {
        if (typeof api === 'undefined') return;
        var res = await api.system.notifications({ limit: 1, unread_only: true });
        var items = Array.isArray(res) ? res : (res.items || []);
        if (dot && items.length > 0) dot.style.display = '';
      } catch(e) {}
    }, 500);
  }

  function initGlobalSearch() {
    var searchInput = document.querySelector('.topbar-search input');
    if (!searchInput) return;
    var debounceTimer;
    var panel = document.createElement('div');
    panel.className = 'search-results-panel';
    searchInput.parentElement.style.position = 'relative';
    searchInput.parentElement.appendChild(panel);

    var searchableItems = [];
    NAV_SECTIONS.forEach(function(section) {
      section.items.forEach(function(item) {
        searchableItems.push({ label: item.label, href: item.href, section: section.title });
      });
    });

    searchInput.addEventListener('input', function() {
      clearTimeout(debounceTimer);
      debounceTimer = setTimeout(function() {
        var q = searchInput.value.trim().toLowerCase();
        if (!q) { panel.innerHTML = ''; panel.style.display = 'none'; return; }
        var results = searchableItems.filter(function(it) {
          return it.label.toLowerCase().indexOf(q) >= 0 || it.section.toLowerCase().indexOf(q) >= 0;
        });
        if (results.length === 0) {
          panel.innerHTML = '<div class="search-no-result">无匹配结果</div>';
        } else {
          panel.innerHTML = results.map(function(r) {
            return '<a class="search-result-item" href="' + resolveHref(r.href) + '">' +
              '<span class="search-result-label">' + r.label + '</span>' +
              '<span class="search-result-section">' + r.section + '</span></a>';
          }).join('');
        }
        panel.style.display = 'block';
      }, 250);
    });

    searchInput.addEventListener('blur', function() {
      setTimeout(function() { panel.style.display = 'none'; }, 200);
    });
    searchInput.addEventListener('focus', function() {
      if (searchInput.value.trim()) searchInput.dispatchEvent(new Event('input'));
    });
  }

  function updatePageTitle(breadcrumbs) {
    if (!breadcrumbs || breadcrumbs.length === 0) return;
    var parts = breadcrumbs.map(function(c) { return c.label; }).reverse();
    document.title = parts.join(' | ');
  }

  function showGlobalLoading() {
    var el = document.getElementById('global-loading');
    if (!el) {
      el = document.createElement('div');
      el.id = 'global-loading';
      el.className = 'global-loading';
      el.innerHTML = '<div class="loading-spinner"></div>';
      document.body.appendChild(el);
    }
    el.style.display = 'flex';
  }

  function hideGlobalLoading() {
    var el = document.getElementById('global-loading');
    if (el) el.style.display = 'none';
  }

  function toggleTheme() {
    var html = document.documentElement;
    var current = html.getAttribute('data-theme');
    var next = current === 'dark' ? 'light' : 'dark';
    html.setAttribute('data-theme', next);
    try { localStorage.setItem('df-theme', next); } catch (e) {}
  }

  /* --- Event listeners --- */

  document.addEventListener('click', function(e) {
    if (e.target.classList.contains('modal-overlay')) e.target.classList.remove('open');
    if (e.target.classList.contains('modal-close') || e.target.closest('.modal-close')) {
      var ov = e.target.closest('.modal-overlay');
      if (ov) ov.classList.remove('open');
    }
  });

  document.addEventListener('keydown', function(e) {
    if (e.key === 'Escape') document.querySelectorAll('.modal-overlay.open').forEach(function(m) { m.classList.remove('open'); });
  });

  window.addEventListener('error', function() {
    showToast('操作出现异常，请重试', 'error');
  });

  window.addEventListener('unhandledrejection', function() {
    showToast('操作出现异常，请重试', 'error');
  });

  function showComingSoonOverlay(moduleName) {
    var page = document.querySelector('.page');
    if (!page) return;
    var overlay = document.createElement('div');
    overlay.className = 'coming-soon-overlay';
    overlay.style.cssText = 'position:absolute;top:0;left:0;right:0;bottom:0;background:rgba(255,255,255,0.85);z-index:100;display:flex;flex-direction:column;align-items:center;justify-content:center;border-radius:12px';
    overlay.innerHTML =
      '<div style="text-align:center;max-width:400px">' +
        '<div style="font-size:48px;margin-bottom:16px">🚧</div>' +
        '<h2 style="margin:0 0 8px;font-size:20px">' + (moduleName || '此模块') + ' 即将推出</h2>' +
        '<p style="color:var(--text-secondary);margin:0 0 24px;font-size:14px">该功能正在开发中，敬请期待。当前页面展示的为设计预览。</p>' +
        '<a href="' + resolveHref('/pages/dashboard.html') + '" class="btn btn-primary">返回工作台</a>' +
      '</div>';
    page.style.position = 'relative';
    page.appendChild(overlay);
    var darkTheme = document.documentElement.getAttribute('data-theme') === 'dark';
    if (darkTheme) overlay.style.background = 'rgba(24,24,27,0.9)';
  }

  document.addEventListener('DOMContentLoaded', function() {
    initTabs();
    var path = decodeURIComponent(window.location.pathname).replace(/\\/g, '/');
    if (path.indexOf('/training/') >= 0) {
      setTimeout(function() { showComingSoonOverlay('训练模块'); }, 100);
    }
    document.addEventListener('click', function(e) {
      var sidebar = document.getElementById('sidebar');
      var overlay = document.querySelector('.sidebar-overlay');
      var toggle = e.target.closest('.mobile-toggle');
      if (sidebar && sidebar.classList.contains('open') && !sidebar.contains(e.target) && !toggle) {
        sidebar.classList.remove('open');
        if (overlay) overlay.classList.remove('open');
      }
    });
  });

  /* --- Restore theme from localStorage --- */
  try {
    var saved = localStorage.getItem('df-theme');
    if (saved === 'dark') document.documentElement.setAttribute('data-theme', 'dark');
  } catch (e) {}

  /* --- Public API --- */
  return {
    NAV_SECTIONS: NAV_SECTIONS,
    icon: icon,
    getBasePath: getBasePath,
    resolveHref: resolveHref,
    initAdminLayout: initAdminLayout,
    toggleSidebar: toggleSidebar,
    initTabs: initTabs,
    openModal: openModal,
    closeModal: closeModal,
    showToast: showToast,
    formatNumber: formatNumber,
    parseServerDate: parseServerDate,
    formatDate: formatDate,
    formatDateTime: formatDateTime,
    withLoading: withLoading,
    confirmAction: confirmAction,
    updatePageTitle: updatePageTitle,
    showGlobalLoading: showGlobalLoading,
    hideGlobalLoading: hideGlobalLoading,
    toggleTheme: toggleTheme
  };
})();

/* --- Global aliases for backward compatibility with onclick attributes and inline scripts --- */
var initAdminLayout = TagCast.initAdminLayout;
var toggleSidebar = TagCast.toggleSidebar;
var openModal = TagCast.openModal;
var closeModal = TagCast.closeModal;
var showToast = TagCast.showToast;
var withLoading = TagCast.withLoading;
var confirmAction = TagCast.confirmAction;
var toggleTheme = TagCast.toggleTheme;
var formatNumber = TagCast.formatNumber;
var formatDate = TagCast.formatDate;
var formatDateTime = TagCast.formatDateTime;
var showGlobalLoading = TagCast.showGlobalLoading;
var hideGlobalLoading = TagCast.hideGlobalLoading;
