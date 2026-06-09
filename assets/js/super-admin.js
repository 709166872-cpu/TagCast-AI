/* ============================================
   TAGCAST — Super Admin Layout & Utilities
   ============================================ */

var SuperAdmin = (function() {
  'use strict';

  var NAV_ITEMS = [
    { id: 'sa-dashboard', label: '平台总览', icon: 'grid', href: '/pages/super-admin/dashboard.html' },
    { id: 'sa-users', label: '用户管理', icon: 'users', href: '/pages/super-admin/users.html' },
    { id: 'sa-projects', label: '项目管理', icon: 'tag', href: '/pages/super-admin/projects.html' },
    { id: 'sa-settings', label: '系统配置', icon: 'settings', href: '/pages/super-admin/settings.html' },
    { id: 'sa-analytics', label: '运营数据', icon: 'bar-chart-2', href: '/pages/super-admin/analytics.html' },
    { id: 'sa-logs', label: '操作日志', icon: 'list', href: '/pages/super-admin/audit-logs.html' },
    { id: 'sa-maintenance', label: '维护工具', icon: 'cpu', href: '/pages/super-admin/maintenance.html' },
  ];

  var SA_API = '/api/super-admin';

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

  function checkAccess() {
    if (!Auth.isLoggedIn()) {
      window.location.href = resolveHref('/pages/login.html');
      return false;
    }
    var user = Auth.getUser();
    if (!user || user.role !== 'super_admin') {
      window.location.href = resolveHref('/pages/dashboard.html');
      return false;
    }
    return true;
  }

  function initLayout(activeId) {
    if (!checkAccess()) return;

    var app = document.querySelector('.app-layout');
    if (!app) return;

    // Sidebar
    var sidebar = document.createElement('aside');
    sidebar.className = 'sidebar';
    sidebar.id = 'sidebar';
    sidebar.setAttribute('role', 'navigation');
    sidebar.setAttribute('aria-label', '超级管理员导航');

    var html = '<div class="sidebar-brand">' +
      '<a href="' + resolveHref('/pages/super-admin/dashboard.html') + '" class="sidebar-brand-link">' +
        '<img class="logo" src="' + resolveHref('/assets/images/logo-sa.svg') + '" alt="TagCast SA">' +
        '<div>' +
          '<div class="brand-name">TagCast</div>' +
          '<div class="brand-sub" style="color:#A78BFA">超级管理员</div>' +
        '</div>' +
      '</a></div><nav class="sidebar-nav">' +
      '<div class="nav-section"><div class="nav-section-title">管理中心</div></div>';

    NAV_ITEMS.forEach(function(item) {
      var isActive = item.id === activeId;
      html += '<a class="nav-item ' + (isActive ? 'active' : '') + '" href="' + resolveHref(item.href) + '" style="' + (isActive ? 'background:#7C3AED' : '') + '">' +
        '<span class="nav-icon">' + TagCast.icon(item.icon) + '</span>' +
        item.label + '</a>';
    });

    // Back to normal admin
    html += '<div class="nav-section" style="margin-top:16px"><div class="nav-section-title">快捷操作</div></div>' +
      '<a class="nav-item" href="' + resolveHref('/pages/dashboard.html') + '">' +
        '<span class="nav-icon">' + TagCast.icon('grid') + '</span>返回普通后台</a>';

    var cachedUser = Auth.getUser();
    var displayName = cachedUser ? cachedUser.username : 'Super Admin';

    html += '</nav>' +
      '<div class="sidebar-footer">' +
        '<div class="user-avatar" style="background:#7C3AED">' + (cachedUser ? cachedUser.username.substring(0, 2).toUpperCase() : 'SA') + '</div>' +
        '<div class="user-info">' +
          '<div class="user-name">' + displayName + '</div>' +
          '<div class="user-role" style="color:#A78BFA">超级管理员</div>' +
        '</div>' +
        '<div class="sidebar-logout" onclick="Auth.logout()" title="退出登录" style="cursor:pointer;margin-left:auto;padding:4px 8px;font-size:12px;color:var(--text-secondary)">' +
          '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/></svg>' +
        '</div>' +
      '</div>';

    sidebar.innerHTML = html;

    // Main content
    var mainContent = document.createElement('div');
    mainContent.className = 'main-content';
    mainContent.id = 'main-content';
    mainContent.setAttribute('role', 'main');

    // Topbar
    var topbar = document.createElement('header');
    topbar.className = 'topbar';
    topbar.style.borderBottom = '2px solid #7C3AED';
    var now = new Date();
    var timeStr = now.toLocaleString('zh-CN', { month:'2-digit', day:'2-digit', year:'numeric', hour:'2-digit', minute:'2-digit', hour12:false });
    topbar.innerHTML = '<div class="breadcrumb"><span style="color:#7C3AED;font-weight:700">SUPER ADMIN</span><span class="separator">/</span><span class="current" id="sa-page-title">—</span></div>' +
      '<div class="topbar-right">' +
        '<div class="topbar-status" style="color:#7C3AED">管理员模式</div>' +
        '<div class="topbar-time">' + timeStr + '</div>' +
        '<div class="theme-toggle" onclick="toggleTheme()" title="切换暗黑模式" role="button" tabindex="0">' +
          '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>' +
        '</div>' +
      '</div>';
    mainContent.appendChild(topbar);

    var pageContent = document.querySelector('.page');
    if (pageContent) {
      pageContent.parentNode.removeChild(pageContent);
      mainContent.appendChild(pageContent);
    }

    app.innerHTML = '';
    app.appendChild(sidebar);
    app.appendChild(mainContent);

    Auth.loadUser();
  }

  function setPageTitle(title) {
    var el = document.getElementById('sa-page-title');
    if (el) el.textContent = title;
    document.title = title + ' — Super Admin — TagCast';
  }

  // API helper
  async function apiGet(path) {
    return api.request(SA_API + path);
  }

  async function apiPost(path, data) {
    return api.request(SA_API + path, { method: 'POST', body: JSON.stringify(data) });
  }

  async function apiPut(path, data) {
    return api.request(SA_API + path, { method: 'PUT', body: JSON.stringify(data) });
  }

  // Confirm password dialog
  function confirmWithPassword(message, callback) {
    var overlay = document.getElementById('sa-confirm-dialog');
    if (!overlay) {
      overlay = document.createElement('div');
      overlay.id = 'sa-confirm-dialog';
      overlay.className = 'modal-overlay';
      overlay.innerHTML =
        '<div class="modal modal-confirm" role="dialog" aria-modal="true">' +
          '<div class="modal-header">' +
            '<h3>安全确认</h3>' +
            '<div class="modal-close" role="button" tabindex="0">×</div>' +
          '</div>' +
          '<div class="modal-body">' +
            '<p class="sa-confirm-message mb-16"></p>' +
            '<div class="form-group" data-field="confirm_password">' +
              '<label class="form-label">请输入您的密码以确认操作</label>' +
              '<input type="password" class="form-input" id="sa-confirm-pwd" placeholder="输入当前密码">' +
            '</div>' +
            '<div class="form-group">' +
              '<label class="form-label">操作理由（可选）</label>' +
              '<input type="text" class="form-input" id="sa-confirm-reason" placeholder="简述操作原因">' +
            '</div>' +
          '</div>' +
          '<div class="modal-footer">' +
            '<button class="btn btn-secondary sa-cancel">取消</button>' +
            '<button class="btn btn-primary sa-ok" style="background:#7C3AED;border-color:#7C3AED">确认执行</button>' +
          '</div>' +
        '</div>';
      document.body.appendChild(overlay);

      overlay.querySelector('.modal-close').addEventListener('click', function() {
        overlay.classList.remove('open');
      });
    }

    overlay.querySelector('.sa-confirm-message').textContent = message;
    document.getElementById('sa-confirm-pwd').value = '';
    document.getElementById('sa-confirm-reason').value = '';
    overlay.classList.add('open');

    var okBtn = overlay.querySelector('.sa-ok');
    var cancelBtn = overlay.querySelector('.sa-cancel');

    // Clone to remove old listeners
    var newOk = okBtn.cloneNode(true);
    var newCancel = cancelBtn.cloneNode(true);
    okBtn.parentNode.replaceChild(newOk, okBtn);
    cancelBtn.parentNode.replaceChild(newCancel, cancelBtn);

    newCancel.addEventListener('click', function() { overlay.classList.remove('open'); });
    newOk.addEventListener('click', function() {
      var pwd = document.getElementById('sa-confirm-pwd').value;
      var reason = document.getElementById('sa-confirm-reason').value;
      if (!pwd) {
        showToast('请输入密码', 'error');
        return;
      }
      overlay.classList.remove('open');
      callback(pwd, reason);
    });
  }

  function formatBytes(bytes) {
    if (bytes === 0) return '0 B';
    var units = ['B', 'KB', 'MB', 'GB', 'TB'];
    var i = Math.floor(Math.log(bytes) / Math.log(1024));
    return (bytes / Math.pow(1024, i)).toFixed(1) + ' ' + units[i];
  }

  return {
    initLayout: initLayout,
    setPageTitle: setPageTitle,
    apiGet: apiGet,
    apiPost: apiPost,
    apiPut: apiPut,
    confirmWithPassword: confirmWithPassword,
    formatBytes: formatBytes,
    checkAccess: checkAccess,
    resolveHref: resolveHref,
  };
})();
