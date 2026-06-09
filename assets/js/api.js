/* ============================================
   TAGCAST — API Client
   ============================================ */

var API_BASE = (window.TAGCAST_CONFIG && window.TAGCAST_CONFIG.API_BASE)
  || localStorage.getItem('df_api_base')
  || '/api';

var _REQUEST_TIMEOUT = 30000;
var _MAX_RETRIES = 2;
var _RETRY_DELAY = 1000;
var _RETRYABLE_STATUSES = [502, 503, 504];

function _sleep(ms) { return new Promise(function(r) { setTimeout(r, ms); }); }

var _ERROR_MESSAGES = {
  0: '网络连接失败，请检查网络或后端服务',
  400: '请求参数错误',
  401: '登录已过期，请重新登录',
  403: '没有权限执行此操作',
  404: '请求的资源不存在',
  413: '上传的文件太大',
  422: '数据格式不正确',
  429: '操作过于频繁，请稍后再试',
  500: '服务器内部错误，请稍后重试',
  502: '服务暂时不可用',
  503: '服务暂时不可用',
  504: '请求超时，请稍后重试'
};

// Robustly extract a human-readable error message from a FastAPI error body.
// FastAPI validation errors return `detail` as an array of {loc,msg,type} objects.
function _extractError(errBody, statusCode) {
  if (!errBody) return _ERROR_MESSAGES[statusCode] || ('请求失败 (' + statusCode + ')');
  var detail = errBody.detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    // Validation error array — join the human-readable messages
    var msgs = detail.map(function(d) {
      if (typeof d === 'string') return d;
      if (d && d.msg) {
        var field = (d.loc && d.loc.length) ? d.loc[d.loc.length - 1] + ': ' : '';
        return field + d.msg;
      }
      return JSON.stringify(d);
    });
    return msgs.join('; ');
  }
  if (detail && typeof detail === 'object' && detail.msg) return detail.msg;
  if (errBody.message && typeof errBody.message === 'string') return errBody.message;
  return _ERROR_MESSAGES[statusCode] || ('请求失败 (' + statusCode + ')');
}

var _pendingMutations = new Map();

var api = {
  async request(url, options) {
    options = options || {};
    var method = (options.method || 'GET').toUpperCase();
    if (method !== 'GET') {
      var dedupeKey = method + ':' + url;
      if (_pendingMutations.has(dedupeKey)) {
        return _pendingMutations.get(dedupeKey);
      }
      var self = this;
      var promise = (async function() {
        try { return await self._doRequest(url, options); }
        finally { _pendingMutations.delete(dedupeKey); }
      })();
      _pendingMutations.set(dedupeKey, promise);
      return promise;
    }
    return this._doRequest(url, options);
  },

  async _doRequest(url, options) {
    options = options || {};
    var token = localStorage.getItem('df_token');
    var headers = {
      'Content-Type': 'application/json'
    };
    if (token) {
      headers['Authorization'] = 'Bearer ' + token;
    }
    if (options.headers) {
      Object.keys(options.headers).forEach(function(k) { headers[k] = options.headers[k]; });
    }
    options.headers = headers;

    var lastError;
    var maxAttempts = (options.method && options.method !== 'GET') ? 1 : _MAX_RETRIES + 1;

    for (var attempt = 0; attempt < maxAttempts; attempt++) {
      if (attempt > 0) await _sleep(_RETRY_DELAY * attempt);

      var res;
      try {
        var controller = new AbortController();
        var timeout = setTimeout(function() { controller.abort(); }, options.timeout || _REQUEST_TIMEOUT);
        options.signal = controller.signal;
        res = await fetch(API_BASE + url, options);
        clearTimeout(timeout);
      } catch (e) {
        if (e.name === 'AbortError') {
          lastError = new Error('请求超时，请稍后重试');
          continue;
        }
        lastError = new Error(_ERROR_MESSAGES[0]);
        continue;
      }

      if (res.status === 401) {
        var refreshed = await api._tryRefresh();
        if (refreshed) {
          options.headers['Authorization'] = 'Bearer ' + localStorage.getItem('df_token');
          try { res = await fetch(API_BASE + url, options); } catch (e) {
            lastError = new Error(_ERROR_MESSAGES[0]);
            continue;
          }
        } else {
          Auth.logout();
          throw new Error(_ERROR_MESSAGES[401]);
        }
      }

      if (_RETRYABLE_STATUSES.indexOf(res.status) >= 0 && attempt < maxAttempts - 1) {
        lastError = new Error(_ERROR_MESSAGES[res.status] || '请求失败');
        continue;
      }

      if (!res.ok) {
        var errBody;
        try { errBody = await res.json(); } catch (e) { errBody = {}; }
        throw new Error(_extractError(errBody, res.status));
      }

      var text = await res.text();
      if (!text) return null;
      return JSON.parse(text);
    }

    throw lastError || new Error('请求失败');
  },

  async upload(url, formData) {
    var token = localStorage.getItem('df_token');
    var headers = {};
    if (token) {
      headers['Authorization'] = 'Bearer ' + token;
    }

    var controller = new AbortController();
    var timeout = setTimeout(function() { controller.abort(); }, 120000);

    var res;
    try {
      res = await fetch(API_BASE + url, {
        method: 'POST',
        headers: headers,
        body: formData,
        signal: controller.signal
      });
    } catch (e) {
      clearTimeout(timeout);
      if (e.name === 'AbortError') throw new Error('上传超时，请检查文件大小或网络');
      throw new Error(_ERROR_MESSAGES[0]);
    }
    clearTimeout(timeout);

    if (!res.ok) {
      var errBody;
      try { errBody = await res.json(); } catch (e) { errBody = {}; }
      throw new Error(_extractError(errBody, res.status));
    }
    return res.json();
  },

  async _tryRefresh() {
    var refreshToken = localStorage.getItem('df_refresh_token');
    if (!refreshToken) return false;
    try {
      var res = await fetch(API_BASE + '/auth/refresh', {
        method: 'POST',
        headers: {
          'Authorization': 'Bearer ' + refreshToken
        }
      });
      if (!res.ok) return false;
      var data = await res.json();
      localStorage.setItem('df_token', data.access_token);
      localStorage.setItem('df_refresh_token', data.refresh_token);
      return true;
    } catch (e) {
      return false;
    }
  },

  auth: {
    login: function(data) {
      return api.request('/auth/login', { method: 'POST', body: JSON.stringify(data) });
    },
    register: function(data) {
      return api.request('/auth/register', { method: 'POST', body: JSON.stringify(data) });
    },
    logout: function() {
      return api.request('/auth/logout', { method: 'POST' });
    },
    me: function() {
      return api.request('/auth/me');
    }
  },

  datasets: {
    list: function(params) {
      var qs = params ? '?' + new URLSearchParams(params).toString() : '';
      return api.request('/datasets' + qs);
    },
    create: function(data) {
      return api.request('/datasets', { method: 'POST', body: JSON.stringify(data) });
    },
    get: function(id) {
      return api.request('/datasets/' + id);
    },
    update: function(id, data) {
      return api.request('/datasets/' + id, { method: 'PUT', body: JSON.stringify(data) });
    },
    delete: function(id) {
      return api.request('/datasets/' + id, { method: 'DELETE' });
    },
    upload: function(id, file) {
      var formData = new FormData();
      formData.append('file', file);
      return api.upload('/datasets/' + id + '/upload', formData);
    },
    preview: function(id, params) {
      params = params || {};
      var qs = '?' + new URLSearchParams(params).toString();
      return api.request('/datasets/' + id + '/preview' + qs);
    },
    stats: function(id) {
      return api.request('/datasets/' + id + '/stats');
    },
    versions: function(id) {
      return api.request('/datasets/' + id + '/versions');
    },
    createVersion: function(id, data) {
      return api.request('/datasets/' + id + '/versions', { method: 'POST', body: JSON.stringify(data) });
    },
    rollbackVersion: function(datasetId, versionId) {
      return api.request('/datasets/' + datasetId + '/versions/' + versionId + '/rollback', { method: 'POST' });
    },
    export: async function(id, opts) {
      // Accepts a format string (legacy) or an options object:
      //   { format: 'jsonl'|'json'|'csv', include_notes: bool, only_reviewed: bool, filename: str }
      opts = (typeof opts === 'string') ? { format: opts } : (opts || {});
      var format = opts.format || 'jsonl';
      var token = localStorage.getItem('df_token');
      var headers = {};
      if (token) {
        headers['Authorization'] = 'Bearer ' + token;
      }
      var params = new URLSearchParams({ format: format });
      if (opts.include_notes != null) params.set('include_notes', String(opts.include_notes));
      if (opts.only_reviewed != null) params.set('only_reviewed', String(opts.only_reviewed));
      var res = await fetch(API_BASE + '/datasets/' + id + '/export?' + params.toString(), {
        headers: headers
      });
      if (!res.ok) {
        var errBody;
        try { errBody = await res.json(); } catch (e) { errBody = {}; }
        throw new Error(errBody.detail || errBody.message || '导出失败');
      }
      var blob = await res.blob();
      var url = URL.createObjectURL(blob);
      var ext = format === 'csv' ? 'csv' : (format === 'json' ? 'json' : 'jsonl');
      var a = document.createElement('a');
      a.href = url;
      a.download = (opts.filename || 'export') + '.' + ext;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    },
    batchDelete: function(ids) {
      return api.request('/datasets/batch/delete', { method: 'POST', body: JSON.stringify(ids) });
    }
  },

  annotation: {
    projects: {
      list: function(params) {
        var qs = params ? '?' + new URLSearchParams(params).toString() : '';
        return api.request('/annotation/projects' + qs);
      },
      create: function(data) {
        return api.request('/annotation/projects', { method: 'POST', body: JSON.stringify(data) });
      },
      get: function(id) {
        return api.request('/annotation/projects/' + id);
      },
      update: function(id, data) {
        return api.request('/annotation/projects/' + id, { method: 'PUT', body: JSON.stringify(data) });
      },
      delete: function(id) {
        return api.request('/annotation/projects/' + id, { method: 'DELETE' });
      },
      members: function(id) {
        return api.request('/annotation/projects/' + id + '/members');
      },
      addMember: function(id, data) {
        return api.request('/annotation/projects/' + id + '/members', { method: 'POST', body: JSON.stringify(data) });
      },
      removeMember: function(id, userId) {
        return api.request('/annotation/projects/' + id + '/members/' + userId, { method: 'DELETE' });
      },
      assign: function(id, data) {
        return api.request('/annotation/projects/' + id + '/assign', { method: 'POST', body: data ? JSON.stringify(data) : undefined });
      },
      assignReviewers: function(id, data) {
        return api.request('/annotation/projects/' + id + '/assign-reviewers', { method: 'POST', body: JSON.stringify(data) });
      },
      removeReviewer: function(id, userId) {
        return api.request('/annotation/projects/' + id + '/reviewers/' + userId, { method: 'DELETE' });
      },
      assignmentSummary: function(id) {
        return api.request('/annotation/projects/' + id + '/assignment-summary');
      },
      results: function(id, params) {
        var qs = params ? '?' + new URLSearchParams(params).toString() : '';
        return api.request('/annotation/projects/' + id + '/results' + qs);
      }
    },
    templates: {
      list: function(params) {
        var qs = params ? '?' + new URLSearchParams(params).toString() : '';
        return api.request('/annotation/templates' + qs);
      },
      create: function(data) {
        return api.request('/annotation/templates', { method: 'POST', body: JSON.stringify(data) });
      },
      get: function(id) {
        return api.request('/annotation/templates/' + id);
      },
      update: function(id, data) {
        return api.request('/annotation/templates/' + id, { method: 'PUT', body: JSON.stringify(data) });
      },
      delete: function(id) {
        return api.request('/annotation/templates/' + id, { method: 'DELETE' });
      }
    },
    workspace: {
      queue: function(projectId, skip, limit, batch) {
        var params = [];
        if (projectId) params.push('project_id=' + projectId);
        if (skip != null) params.push('skip=' + skip);
        if (limit != null) params.push('limit=' + limit);
        if (batch != null) params.push('batch=' + batch);
        var qs = params.length ? '?' + params.join('&') : '';
        return api.request('/annotation/workspace/queue' + qs);
      },
      submit: function(data) {
        return api.request('/annotation/workspace/submit', { method: 'POST', body: JSON.stringify(data) });
      },
      draft: function(data) {
        return api.request('/annotation/workspace/draft', { method: 'POST', body: JSON.stringify(data) });
      },
      aiSuggest: function(data) {
        return api.request('/annotation/workspace/ai-suggest', { method: 'POST', body: JSON.stringify(data) });
      }
    },
    review: {
      queue: function(projectId, limit, skip) {
        var params = [];
        if (projectId) params.push('project_id=' + projectId);
        if (limit != null) params.push('limit=' + limit);
        if (skip != null) params.push('skip=' + skip);
        return api.request('/annotation/review/queue' + (params.length ? '?' + params.join('&') : ''));
      },
      pass: function(taskId, data) {
        return api.request('/annotation/review/' + taskId + '/pass', { method: 'POST', body: data ? JSON.stringify(data) : undefined });
      },
      reject: function(taskId, data) {
        return api.request('/annotation/review/' + taskId + '/reject', { method: 'POST', body: JSON.stringify(data) });
      }
    },
    audit: {
      queue: function(projectId, batchNumber) {
        var params = [];
        if (projectId) params.push('project_id=' + projectId);
        if (batchNumber != null) params.push('batch_number=' + batchNumber);
        params.push('limit=200');
        return api.request('/annotation/audit/queue?' + params.join('&'));
      },
      pass: function(taskId, data) {
        return api.request('/annotation/audit/' + taskId + '/pass', { method: 'POST', body: data ? JSON.stringify(data) : undefined });
      },
      reject: function(taskId, data) {
        return api.request('/annotation/audit/' + taskId + '/reject', { method: 'POST', body: JSON.stringify(data) });
      }
    },
    qcSummary: function(projectId) {
      return api.request('/annotation/projects/' + projectId + '/qc-summary');
    },
    qcConfirm: function(projectId, data) {
      return api.request('/annotation/projects/' + projectId + '/qc-confirm', { method: 'POST', body: JSON.stringify(data) });
    },
    auditConfirm: function(projectId, data) {
      return api.request('/annotation/projects/' + projectId + '/audit-confirm', { method: 'POST', body: JSON.stringify(data) });
    },
    myTasks: function() {
      return api.request('/annotation/my-tasks');
    }
  },

  labels: {
    list: function(params) {
      var qs = params ? '?' + new URLSearchParams(params).toString() : '';
      return api.request('/labels' + qs);
    },
    create: function(data) {
      return api.request('/labels', { method: 'POST', body: JSON.stringify(data) });
    },
    get: function(id) {
      return api.request('/labels/' + id);
    },
    update: function(id, data) {
      return api.request('/labels/' + id, { method: 'PUT', body: JSON.stringify(data) });
    },
    delete: function(id) {
      return api.request('/labels/' + id, { method: 'DELETE' });
    }
  },

  evaluation: {
    list: function(params) {
      var qs = params ? '?' + new URLSearchParams(params).toString() : '';
      return api.request('/evaluation/evaluations' + qs);
    },
    create: function(data) {
      return api.request('/evaluation/evaluations', { method: 'POST', body: JSON.stringify(data) });
    },
    get: function(id) {
      return api.request('/evaluation/evaluations/' + id);
    },
    update: function(id, data) {
      return api.request('/evaluation/evaluations/' + id, { method: 'PUT', body: JSON.stringify(data) });
    },
    run: function(id) {
      return api.request('/evaluation/evaluations/' + id + '/run', { method: 'POST' });
    },
    complete: function(id, data) {
      return api.request('/evaluation/evaluations/' + id + '/complete', { method: 'POST', body: JSON.stringify(data) });
    },
    report: function(id) {
      return api.request('/evaluation/evaluations/' + id + '/report');
    },
    compare: function(ids) {
      return api.request('/evaluation/evaluations/compare', { method: 'POST', body: JSON.stringify({ evaluation_ids: ids }) });
    },
    metrics: function() {
      return api.request('/evaluation/evaluations/metrics');
    },
    models: {
      list: function(params) {
        var qs = params ? '?' + new URLSearchParams(params).toString() : '';
        return api.request('/evaluation/models' + qs);
      },
      create: function(data) {
        return api.request('/evaluation/models', { method: 'POST', body: JSON.stringify(data) });
      },
      get: function(id) {
        return api.request('/evaluation/models/' + id);
      }
    }
  },

  users: {
    list: function(params) {
      var qs = params ? '?' + new URLSearchParams(params).toString() : '';
      return api.request('/users' + qs);
    },
    membersSimple: function() {
      return api.request('/users/members/simple');
    },
    get: function(id) {
      return api.request('/users/' + id);
    },
    update: function(id, data) {
      return api.request('/users/' + id, { method: 'PUT', body: JSON.stringify(data) });
    },
    delete: function(id) {
      return api.request('/users/' + id, { method: 'DELETE' });
    },
    changePassword: function(data) {
      return api.request('/users/me/password', { method: 'POST', body: JSON.stringify(data) });
    }
  },

  system: {
    dashboard: function() {
      return api.request('/system/dashboard/stats');
    },
    health: function() {
      return api.request('/system/health');
    },
    logs: function(params) {
      var qs = params ? '?' + new URLSearchParams(params).toString() : '';
      return api.request('/system/logs' + qs);
    },
    settings: function() {
      return api.request('/system/settings');
    },
    updateSettings: function(data) {
      return api.request('/system/settings', { method: 'PUT', body: JSON.stringify(data) });
    },
    notifications: function(params) {
      var qs = params ? '?' + new URLSearchParams(params).toString() : '';
      return api.request('/system/notifications' + qs);
    },
    markNotificationRead: function(id) {
      return api.request('/system/notifications/' + id + '/read', { method: 'POST' });
    },
    markAllNotificationsRead: function() {
      return api.request('/system/notifications/read-all', { method: 'POST' });
    },
    sendNotification: function(data) {
      return api.request('/system/notifications/send', { method: 'POST', body: JSON.stringify(data) });
    },
    apiKeys: function() {
      return api.request('/system/api-keys');
    },
    createApiKey: function(data) {
      return api.request('/system/api-keys', { method: 'POST', body: JSON.stringify(data) });
    },
    deleteApiKey: function(id) {
      return api.request('/system/api-keys/' + id, { method: 'DELETE' });
    }
  },

  teams: {
    list: function(params) {
      var qs = params ? '?' + new URLSearchParams(params).toString() : '';
      return api.request('/teams' + qs);
    },
    create: function(data) {
      return api.request('/teams', { method: 'POST', body: JSON.stringify(data) });
    },
    get: function(id) {
      return api.request('/teams/' + id);
    },
    update: function(id, data) {
      return api.request('/teams/' + id, { method: 'PUT', body: JSON.stringify(data) });
    },
    delete: function(id) {
      return api.request('/teams/' + id, { method: 'DELETE' });
    },
    members: function(id) {
      return api.request('/teams/' + id + '/members');
    },
    addMember: function(id, data) {
      return api.request('/teams/' + id + '/members', { method: 'POST', body: JSON.stringify(data) });
    },
    removeMember: function(teamId, userId) {
      return api.request('/teams/' + teamId + '/members/' + userId, { method: 'DELETE' });
    }
  }
};
