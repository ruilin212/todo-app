/* 待办清单前端：优先调用 Flask API；后端不可用时回退到 localStorage。 */
(function () {
  'use strict';
  var STORAGE_KEY = 'todo-app-tasks-v1';
  var CATEGORY_LABELS = { work: '工作', life: '生活', other: '其他' };
  var PRIORITY_LABELS = { high: '高', medium: '中', low: '低' };
  var RECURRING_LABELS = { none: '', daily: '每天重复', weekly: '每周重复' };

  var $ = function (id) { return document.getElementById(id); };
  var titleInput = $('titleInput'), categorySelect = $('categorySelect'),
      prioritySelect = $('prioritySelect'), dueInput = $('dueInput'),
      recurringSelect = $('recurringSelect'), tagsInput = $('tagsInput'),
      addBtn = $('addBtn'), taskList = $('taskList'), countText = $('countText'),
      clearDoneBtn = $('clearDoneBtn'), searchInput = $('searchInput'),
      sortSelect = $('sortSelect'), tagFilter = $('tagFilter'),
      offlineBanner = $('offlineBanner');

  var tasks = [];
  var filter = 'all';
  var offline = false;

  async function api(path, opts) {
    var res = await fetch(path, Object.assign({ headers: { 'Content-Type': 'application/json' } }, opts || {}));
    if (!res.ok) {
      var err = await res.json().catch(function () { return {}; });
      throw new Error(err.error || ('请求失败 ' + res.status));
    }
    return res.json();
  }

  // ---- 本地回退（localStorage）----
  function localLoad() {
    try { var p = JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]'); return Array.isArray(p) ? p : []; }
    catch (e) { return []; }
  }
  function localSave() { try { localStorage.setItem(STORAGE_KEY, JSON.stringify(tasks)); } catch (e) {} }
  function localId() { return Date.now().toString(36) + Math.random().toString(36).slice(2, 8); }

  async function refresh() {
    try {
      var params = new URLSearchParams({ status: filter, sort: sortSelect.value });
      if (searchInput.value.trim()) params.set('q', searchInput.value.trim());
      if (tagFilter.value) params.set('tag', tagFilter.value);
      tasks = await api('/api/tasks?' + params.toString());
      var stats = await api('/api/stats');
      $('statTotal').textContent = stats.total;
      $('statActive').textContent = stats.active;
      $('statDoneWeek').textContent = stats.done_this_week;
      $('statOverdue').textContent = stats.overdue;
      var tags = await api('/api/tags');
      var cur = tagFilter.value;
      tagFilter.innerHTML = '<option value="">全部标签</option>' +
        tags.map(function (t) { return '<option value="' + esc(t.name) + '">' + esc(t.name) + ' (' + t.count + ')</option>'; }).join('');
      tagFilter.value = cur;
      offline = false;
    } catch (e) {
      offline = true;
      tasks = localLoad();
    }
    offlineBanner.hidden = !offline;
    render();
  }

  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function isOverdue(t) {
    if (!t.due || t.done) return false;
    var today = new Date(); today.setHours(0, 0, 0, 0);
    return new Date(t.due + 'T00:00:00') < today;
  }

  function parseTags() {
    return tagsInput.value.split(/[，,]/).map(function (s) { return s.trim(); }).filter(Boolean);
  }

  async function addTask() {
    var title = titleInput.value.trim();
    if (!title) { titleInput.focus(); return; }
    var payload = { title: title, category: categorySelect.value, priority: prioritySelect.value,
                    due: dueInput.value || null, recurring: recurringSelect.value, tags: parseTags() };
    try {
      await api('/api/tasks', { method: 'POST', body: JSON.stringify(payload) });
    } catch (e) {
      tasks.unshift(Object.assign({ id: localId(), done: false, subtasks: [], created_at: new Date().toISOString() }, payload));
      localSave();
    }
    titleInput.value = ''; dueInput.value = ''; tagsInput.value = ''; titleInput.focus();
    refresh();
  }

  async function toggleTask(t) {
    if (offline) { t.done = !t.done; localSave(); render(); return; }
    await api('/api/tasks/' + t.id + '/toggle', { method: 'POST' });
    refresh();
  }

  async function deleteTask(t) {
    if (offline) { tasks = tasks.filter(function (x) { return x.id !== t.id; }); localSave(); render(); return; }
    await api('/api/tasks/' + t.id, { method: 'DELETE' });
    refresh();
  }

  async function addSubtask(t, input) {
    var title = input.value.trim();
    if (!title) return;
    if (offline) { t.subtasks.push({ id: localId(), title: title, done: false }); localSave(); render(); return; }
    await api('/api/tasks/' + t.id + '/subtasks', { method: 'POST', body: JSON.stringify({ title: title }) });
    refresh();
  }

  async function toggleSubtask(st) {
    if (offline) { st.done = !st.done; localSave(); render(); return; }
    await api('/api/subtasks/' + st.id, { method: 'PUT', body: JSON.stringify({ done: !st.done }) });
    refresh();
  }

  async function deleteSubtask(st) {
    if (offline) return; // 本地模式下暂不支持单独删子任务，刷新后以服务器为准
    await api('/api/subtasks/' + st.id, { method: 'DELETE' });
    refresh();
  }

  function render() {
    var list = tasks;
    if (offline) {
      if (filter === 'active') list = list.filter(function (t) { return !t.done; });
      if (filter === 'done') list = list.filter(function (t) { return t.done; });
      var q = searchInput.value.trim();
      if (q) list = list.filter(function (t) { return t.title.indexOf(q) !== -1 || (t.tags || []).join(',').indexOf(q) !== -1; });
      var active = tasks.filter(function (t) { return !t.done; }).length;
      countText.textContent = '共 ' + tasks.length + ' 项 · 未完成 ' + active + ' · 已完成 ' + (tasks.length - active);
      $('statTotal').textContent = tasks.length;
      $('statActive').textContent = active;
      $('statOverdue').textContent = tasks.filter(isOverdue).length;
      $('statDoneWeek').textContent = '—';
    } else {
      var a = tasks.filter(function (t) { return !t.done; }).length;
      countText.textContent = '共 ' + tasks.length + ' 项（当前筛选）· 未完成 ' + a + ' · 已完成 ' + (tasks.length - a);
    }
    document.querySelectorAll('.filters button[data-filter]').forEach(function (b) {
      b.classList.toggle('active', b.getAttribute('data-filter') === filter);
    });
    if (!list.length) {
      taskList.innerHTML = '<div class="empty">这里没有符合条件的事项。</div>';
      return;
    }
    taskList.innerHTML = '';
    list.forEach(function (t) {
      var row = document.createElement('div');
      row.className = 'task' + (t.done ? ' done' : '');
      var top = document.createElement('div');
      top.className = 'task-row';
      var cb = document.createElement('input');
      cb.type = 'checkbox'; cb.checked = !!t.done;
      cb.addEventListener('change', function () { toggleTask(t); });
      var body = document.createElement('div');
      body.className = 'body';
      var title = document.createElement('div');
      title.className = 'title'; title.textContent = t.title;
      var meta = document.createElement('div');
      meta.className = 'meta';
      meta.innerHTML =
        '<span class="tag tag-' + esc(t.category) + '">' + esc(CATEGORY_LABELS[t.category] || '其他') + '</span>' +
        '<span class="tag tag-' + esc(t.priority) + '">' + esc(PRIORITY_LABELS[t.priority] || '中') + '优先级</span>' +
        (t.due ? '<span class="' + (isOverdue(t) ? 'overdue' : '') + '">截止 ' + esc(t.due) + (isOverdue(t) ? '（已逾期）' : '') + '</span>' : '') +
        (RECURRING_LABELS[t.recurring] ? '<span>' + esc(RECURRING_LABELS[t.recurring]) + '</span>' : '') +
        (t.tags || []).map(function (tag) { return '<span class="tag tag-free">#' + esc(tag) + '</span>'; }).join('');
      body.appendChild(title); body.appendChild(meta);
      var del = document.createElement('button');
      del.className = 'del'; del.textContent = '×';
      del.addEventListener('click', function () { deleteTask(t); });
      top.appendChild(cb); top.appendChild(body); top.appendChild(del);
      row.appendChild(top);

      var subs = document.createElement('div');
      subs.className = 'subtasks';
      (t.subtasks || []).forEach(function (st) {
        var s = document.createElement('div');
        s.className = 'subtask' + (st.done ? ' done' : '');
        var scb = document.createElement('input');
        scb.type = 'checkbox'; scb.checked = !!st.done;
        scb.addEventListener('change', function () { toggleSubtask(st); });
        var span = document.createElement('span'); span.textContent = st.title;
        var sdel = document.createElement('button');
        sdel.className = 'del'; sdel.textContent = '×';
        sdel.addEventListener('click', function () { deleteSubtask(st); });
        s.appendChild(scb); s.appendChild(span); s.appendChild(sdel);
        subs.appendChild(s);
      });
      row.appendChild(subs);
      var subAdd = document.createElement('div');
      subAdd.className = 'sub-add';
      var subInput = document.createElement('input');
      subInput.placeholder = '添加子任务…';
      subInput.addEventListener('keydown', function (e) { if (e.key === 'Enter') addSubtask(t, subInput); });
      var subBtn = document.createElement('button');
      subBtn.className = 'small secondary'; subBtn.textContent = '添加子任务';
      subBtn.addEventListener('click', function () { addSubtask(t, subInput); });
      subAdd.appendChild(subInput); subAdd.appendChild(subBtn);
      row.appendChild(subAdd);
      taskList.appendChild(row);
    });
  }

  addBtn.addEventListener('click', addTask);
  titleInput.addEventListener('keydown', function (e) { if (e.key === 'Enter') addTask(); });
  document.querySelectorAll('.filters button[data-filter]').forEach(function (b) {
    b.addEventListener('click', function () { filter = b.getAttribute('data-filter'); refresh(); });
  });
  searchInput.addEventListener('input', refresh);
  sortSelect.addEventListener('change', refresh);
  tagFilter.addEventListener('change', refresh);
  clearDoneBtn.addEventListener('click', async function () {
    if (!window.confirm('确定要清除全部已完成事项吗？')) return;
    if (offline) { tasks = tasks.filter(function (t) { return !t.done; }); localSave(); render(); return; }
    await api('/api/tasks/completed', { method: 'DELETE' });
    refresh();
  });
  $('exportBtn').addEventListener('click', async function () {
    var data = offline ? tasks : await api('/api/tasks/export');
    var blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
    var a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = 'todo-export.json'; a.click();
  });
  $('importBtn').addEventListener('click', function () { $('importFile').click(); });
  $('importFile').addEventListener('change', async function (e) {
    var file = e.target.files[0];
    if (!file) return;
    var data = JSON.parse(await file.text());
    if (offline) { tasks = tasks.concat(data); localSave(); render(); return; }
    await api('/api/tasks/import', { method: 'POST', body: JSON.stringify(data) });
    refresh();
  });

  refresh();
})();
