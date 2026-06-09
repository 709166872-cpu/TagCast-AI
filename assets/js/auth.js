/* ============================================
   TagCast — Auth State Management
   ============================================ */

var Auth = {
  _userCache: null,

  isLoggedIn: function() {
    return !!localStorage.getItem('df_token');
  },

  getToken: function() {
    return localStorage.getItem('df_token');
  },

  setToken: function(tokenData) {
    localStorage.setItem('df_token', tokenData.access_token);
    localStorage.setItem('df_refresh_token', tokenData.refresh_token);
  },

  logout: function() {
    try { api.auth.logout(); } catch (e) {}
    localStorage.removeItem('df_token');
    localStorage.removeItem('df_refresh_token');
    localStorage.removeItem('df_user');
    Auth._userCache = null;
    var basePath = TagCast ? TagCast.getBasePath() : '../';
    window.location.href = basePath + 'pages/login.html';
  },

  requireAuth: function() {
    if (!Auth.isLoggedIn()) {
      var basePath = TagCast ? TagCast.getBasePath() : '../';
      window.location.href = basePath + 'pages/login.html';
      return false;
    }
    return true;
  },

  getUser: function() {
    if (Auth._userCache) return Auth._userCache;
    var stored = localStorage.getItem('df_user');
    if (stored) {
      try {
        Auth._userCache = JSON.parse(stored);
        return Auth._userCache;
      } catch (e) {}
    }
    return null;
  },

  loadUser: async function() {
    if (!Auth.isLoggedIn()) return null;
    try {
      var user = await api.auth.me();
      Auth._userCache = user;
      localStorage.setItem('df_user', JSON.stringify(user));
      Auth._updateSidebarUser(user);
      return user;
    } catch (e) {
      return Auth.getUser();
    }
  },

  _updateSidebarUser: function(user) {
    if (!user) return;
    var nameEl = document.querySelector('.sidebar-footer .user-name');
    var roleEl = document.querySelector('.sidebar-footer .user-role');
    var avatarEl = document.querySelector('.sidebar-footer .user-avatar');
    if (nameEl) nameEl.textContent = user.username;
    if (roleEl) {
      var roleMap = {
        super_admin: '超级管理员',
        admin: '管理员',
        algorithm_engineer: '算法工程师',
        annotator: '标注员',
        reviewer: '审核员',
        project_manager: '项目经理'
      };
      roleEl.textContent = roleMap[user.role] || user.role;
    }
    if (avatarEl) {
      var initials = (user.username || '').substring(0, 2).toUpperCase();
      avatarEl.textContent = initials;
    }
  },

  initials: function(username) {
    if (!username) return '??';
    return username.substring(0, 2).toUpperCase();
  }
};
