/**
 * 前后端桥接层
 * ------------------------------------------------------------------
 * 原 web/ 目录是纯 localStorage 静态原型。此脚本在页面加载后请求
 * FastAPI 后端的项目中心接口，用真实数据库数据替换首页/项目中心的卡片。
 * 后端不可用时静默跳过，页面回退为原有原型内容。
 *
 * 后端地址优先级：
 *   1. config.js 中的 window.HUNNAN_API_BASE
 *   2. localStorage.qn_api_base
 *   3. 空字符串（与前端同源，即由 FastAPI 同时托管前后端）
 */
(function () {
  'use strict';

  var API_BASE = window.HUNNAN_API_BASE || '';
  try { API_BASE = API_BASE || localStorage.getItem('qn_api_base') || ''; } catch (e) {}
  var SHARECODE = window.HUNNAN_SHARECODE || '';
  var PREFIX = '/api/v1';

  function apiUrl(path) {
    var url = API_BASE.replace(/\/$/, '') + PREFIX + path;
    if (SHARECODE) url += (url.indexOf('?') >= 0 ? '&' : '?') + 'sharecode=' + encodeURIComponent(SHARECODE);
    return url;
  }

  function esc(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  function coverUrl(item, index) {
    if (item.cover_url && /^https?:|^\/|^assets\//.test(item.cover_url)) return esc(item.cover_url);
    return 'assets/bg/b' + String((index % 13) + 1).padStart(2, '0') + '.jpg';
  }

  /** 生成项目中心卡片（与原型 .pcard 结构保持一致） */
  function projectCard(item, index) {
    var isDemand = item.type === 'demand';
    var href = 'detail.html?type=' + (isDemand ? 'demand' : 'case') + '&id=' + item.id;
    var a = document.createElement('a');
    a.className = 'pcard';
    a.href = href;
    a.dataset.cat = item.category || (isDemand ? '企业需求' : '团队案例');
    a.dataset.fav = String(item.favorite_count || 0);
    a.dataset.order = String(index);
    a.dataset.apiId = String(item.id);
    a.dataset.apiType = item.type;
    a.innerHTML =
      '<div class="pcard__media"><img src="' + coverUrl(item, index) + '" alt="" loading="lazy" /></div>' +
      '<div class="pcard__body">' +
        '<h3 class="pcard__t">' + esc(item.title) + '</h3>' +
        '<p class="pcard__d">' + esc(item.summary || '') + '</p>' +
        '<div class="pcard__meta">' +
          '<span class="pcard__org"><i>' + (isDemand ? '企' : '校') + '</i><span>' + esc(item.org_name || '') + '</span></span>' +
        '</div>' +
      '</div>';
    return a;
  }

  /** 生成首页轮播卡片 */
  function homeCard(item, index) {
    var article = document.createElement('article');
    article.className = 'proj-card';
    article.dataset.apiId = String(item.id);
    article.innerHTML =
      '<figure class="proj-card__pic"><img src="' + coverUrl(item, index + 2) + '" alt="" loading="lazy" /></figure>' +
      '<div class="proj-card__body">' +
        '<h3 class="proj-card__t">' + esc(item.title) + '</h3>' +
        '<p class="proj-card__d">' + esc(item.summary || '') + '</p>' +
      '</div>';
    return article;
  }

  function fillGrid(selector, items, offset, limit) {
    var grid = document.querySelector(selector);
    if (!grid || !items.length) return 0;
    var empty = grid.parentNode && grid.parentNode.querySelector('.empty');
    var list = items.slice(offset, offset + limit);
    if (!list.length) return 0;
    grid.innerHTML = '';
    list.forEach(function (item, i) { grid.appendChild(projectCard(item, offset + i)); });
    if (empty) empty.hidden = true;
    return list.length;
  }

  function applyProjects(items) {
    /* 首页推荐轮播 */
    var view = document.getElementById('projView');
    if (view && items.length) {
      view.innerHTML = '';
      items.slice(0, 8).forEach(function (item, i) { view.appendChild(homeCard(item, i)); });
    }

    /* 项目中心：推荐区 / 企业需求 / 团队案例 */
    var demands = items.filter(function (x) { return x.type === 'demand'; });
    var cases = items.filter(function (x) { return x.type !== 'demand'; });

    fillGrid('.view[data-view="recommend"] [data-grid]', items, 0, 4);
    fillGrid('#enterpriseGrid', demands, 0, 20);
    fillGrid('#academyGrid', cases, 0, 20);

    document.dispatchEvent(new CustomEvent('hunnan:projects-loaded', { detail: items }));
  }

  function request(path, options) {
    var opts = options || {};
    var headers = Object.assign({}, opts.headers || {});
    var token = null;
    try { token = localStorage.getItem('qn_token'); } catch (e) {}
    if (token) headers.Authorization = 'Bearer ' + token;
    if (opts.body && !(opts.body instanceof FormData)) headers['Content-Type'] = 'application/json';
    return fetch(apiUrl(path), {
      method: opts.method || 'GET',
      headers: headers,
      body: opts.body && !(opts.body instanceof FormData) ? JSON.stringify(opts.body) : opts.body,
      credentials: 'omit'
    }).then(function (res) {
      if (!res.ok) throw new Error('HTTP ' + res.status);
      return res.json();
    });
  }

  /* 暴露给页面后续接入登录、统计、详情等能力 */
  window.HunnanAPI = {
    base: API_BASE,
    request: request,
    getProjects: function (params) {
      var q = new URLSearchParams(params || {}).toString();
      return request('/projects' + (q ? '?' + q : ''));
    },
    getStats: function () { return request('/stats/overview'); },
    login: function (phone, password) {
      return request('/auth/login', { method: 'POST', body: { phone: phone, password: password } })
        .then(function (data) {
          try { localStorage.setItem('qn_token', data.access_token); } catch (e) {}
          return data;
        });
    },
    me: function () { return request('/auth/me'); }
  };

  request('/projects?type=all&page=1&page_size=30&sort=recommend')
    .then(function (data) {
      var items = data && data.items;
      if (!items || !items.length) return;
      applyProjects(items);
      document.documentElement.setAttribute('data-hunnan-api', 'connected');
    })
    .catch(function () {
      /* 后端不可达：保留静态原型内容 */
      document.documentElement.setAttribute('data-hunnan-api', 'offline');
    });
})();
