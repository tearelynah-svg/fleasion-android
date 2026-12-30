(function () {
  'use strict';

  var bridge = window.Fleasion;
  function $(id) { return document.getElementById(id); }
  function esc(text) {
    return String(text == null ? '' : text).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  var DEFAULT_CFG = {
    replacement_rules: [
      {
        name: 'T 刀换刺刀',
        replace_ids: [112252457822091],
        mode: 'id',
        enabled: true,
        with_id: 102494180582003
      }
    ]
  };

  var state = {
    configs: [], selected: '', running: false, status: '未启动',
    log: '', root: false, robloxUid: '', tun: '',
    fflags: { enabled: false, flags: {} }
  };
  var currentProfile = '';
  var rules = [];
  var selectedRule = -1;
  var formMode = 'id';
  var fflags = { enabled: false, flags: {} };
  var mirror = { enabled: true, prefix: 'https://gh-proxy.com/' };
  var lastLog = null;
  var toastTimer = 0;
  var modalOk = null;
  var modalInputMode = true;

  function toast(text) {
    var el = $('toast');
    el.textContent = text;
    el.classList.remove('hidden');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.classList.add('hidden'); }, 2200);
  }

  function openModal(opts) {
    $('modalTitle').textContent = opts.title || '';
    $('modalHint').textContent = opts.hint || '';
    var input = $('modalInput');
    modalInputMode = opts.input !== false;
    if (modalInputMode) {
      input.classList.remove('hidden');
      input.value = opts.value || '';
      input.style.height = (opts.height || 220) + 'px';
    } else {
      input.classList.add('hidden');
    }
    modalOk = opts.onOk || null;
    $('modal').classList.remove('hidden');
    if (modalInputMode) setTimeout(function () { input.focus(); }, 60);
  }

  function closeModal() {
    $('modal').classList.add('hidden');
    modalOk = null;
  }

  function readHost() {
    try {
      var raw = bridge.getState();
      var obj = JSON.parse(raw || '{}');
      return obj && typeof obj === 'object' ? obj : {};
    } catch (error) {
      return {};
    }
  }

  function applyHost(s) {
    if (!s || typeof s !== 'object') return;
    state.running = !!s.running;
    state.status = s.status || '未启动';
    state.log = s.log || '';
    state.root = !!s.root;
    state.robloxUid = s.robloxUid || '';
    state.tun = s.tun || '';
    if (Array.isArray(s.configs)) state.configs = s.configs;
    if (typeof s.selected === 'string') state.selected = s.selected;
  }

  function refreshConfigs() {
    var s = readHost();
    if (Array.isArray(s.configs)) state.configs = s.configs;
  }

  function flattenCfg(cfg) {
    var out = [];
    function walk(list) {
      if (!Array.isArray(list)) return;
      for (var i = 0; i < list.length; i++) {
        var r = list[i];
        if (!r || typeof r !== 'object') continue;
        if (r.type === 'group') {
          walk(r.children);
          continue;
        }
        var ids = [];
        if (Array.isArray(r.replace_ids)) {
          for (var j = 0; j < r.replace_ids.length; j++) {
            var raw = r.replace_ids[j];
            var n = NaN;
            if (typeof raw === 'number') n = raw;
            else if (typeof raw === 'string' && /^\d+$/.test(raw.trim())) n = Number(raw.trim());
            if (isFinite(n) && n > 80 && ids.indexOf(n) < 0) ids.push(n);
          }
        }
        if (!ids.length) continue;
        var mode = typeof r.mode === 'string' && r.mode ? r.mode : (r.remove === true ? 'remove' : 'id');
        if (mode !== 'id' && mode !== 'remove' && mode !== 'cdn' && mode !== 'local') continue;
        var rule = {
          name: typeof r.name === 'string' && r.name ? r.name : '规则',
          replace_ids: ids,
          mode: mode,
          enabled: r.enabled !== false,
          with_id: null,
          cdn_url: '',
          local_path: ''
        };
        if (mode === 'id') {
          if (r.with_id === null || r.with_id === undefined) {
            mode = 'remove';
          } else {
            var w = Number(r.with_id);
            if (isFinite(w) && w > 80) {
              rule.with_id = w;
            } else {
              mode = 'remove';
            }
          }
        } else if (mode === 'cdn') {
          rule.cdn_url = typeof r.cdn_url === 'string' ? r.cdn_url : '';
        } else if (mode === 'local') {
          rule.local_path = typeof r.local_path === 'string' ? r.local_path : '';
        }
        rule.mode = mode;
        out.push(rule);
      }
    }
    walk(cfg && cfg.replacement_rules);
    return out;
  }

  function cfgJsonFromRules() {
    var arr = rules.map(function (r) {
      var o = {
        name: r.name || '规则',
        replace_ids: r.replace_ids.slice(),
        mode: r.mode === 'remove' ? 'id' : r.mode,
        enabled: r.enabled !== false
      };
      if (r.mode === 'id') o.with_id = r.with_id;
      else if (r.mode === 'cdn') o.cdn_url = r.cdn_url || '';
      else if (r.mode === 'local') o.local_path = r.local_path || '';
      return o;
    });
    return { replacement_rules: arr };
  }

  function modeLabel(mode) {
    return { id: 'ID', remove: '移除', local: '本地', cdn: 'CDN' }[mode] || mode;
  }

  function ruleTarget(rule) {
    if (!rule) return '';
    if (rule.mode === 'id') return rule.with_id == null ? '' : String(rule.with_id);
    if (rule.mode === 'cdn') return rule.cdn_url || '';
    if (rule.mode === 'local') return rule.local_path || '';
    return '—';
  }

  function renderProfileSelect() {
    var select = $('profileSelect');
    var html = '';
    if (!state.configs.length) {
      html = '<option value="">（无配置）</option>';
    } else {
      state.configs.forEach(function (name) {
        html += '<option value="' + esc(name) + '">' + esc(name) + '</option>';
      });
    }
    select.innerHTML = html;
    if (currentProfile && state.configs.indexOf(currentProfile) >= 0) {
      select.value = currentProfile;
    }
  }

  function renderRules() {
    var box = $('ruleRows');
    if (!rules.length) {
      box.innerHTML = '<div class="empty">还没有规则，在下方添加，或导入 / 粘贴官方 cfg。</div>';
    } else {
      var html = '';
      rules.forEach(function (r, i) {
        var cls = 'trow' + (i === selectedRule ? ' sel' : '') + (r.enabled === false ? ' disabled' : '');
        var modeCls = r.mode === 'id' ? 'id' : (r.mode === 'remove' ? 'rm' : (r.mode === 'local' ? 'lc' : 'cd'));
        var target = ruleTarget(r) || '—';
        html += '<div class="' + cls + '" data-index="' + i + '">' +
          '<span class="name">' + esc(r.name || '规则') + '</span>' +
          '<span><i class="mode ' + modeCls + '">' + modeLabel(r.mode) + '</i></span>' +
          '<span class="cnt">' + r.replace_ids.length + ' 个 ID</span>' +
          '<span class="target">' + esc(target) + '</span>' +
          '</div>';
      });
      box.innerHTML = html;
    }
    $('selectedInfo').textContent = (selectedRule >= 0 && rules[selectedRule])
      ? '已选：' + (rules[selectedRule].name || '规则')
      : '未选择';
    updateStrip();
  }

  function updateStrip() {
    var enabled = rules.filter(function (r) { return r.enabled !== false; }).length;
    $('enabledStrip').textContent = '配置：' + (currentProfile || '—') + ' · ' +
      rules.length + ' 条规则 · 启用 ' + enabled + ' 条';
  }

  function updateModeUi() {
    var chips = document.querySelectorAll('#modeChips .chip');
    for (var i = 0; i < chips.length; i++) {
      if (chips[i].getAttribute('data-mode') === formMode) chips[i].classList.add('on');
      else chips[i].classList.remove('on');
    }
    var field = $('targetField');
    if (formMode === 'remove') {
      field.style.display = 'none';
      return;
    }
    field.style.display = 'grid';
    if (formMode === 'id') {
      $('targetLabel').textContent = '替换为';
      $('ruleTarget').placeholder = '新资产 ID';
    } else if (formMode === 'cdn') {
      $('targetLabel').textContent = 'CDN 链接';
      $('ruleTarget').placeholder = 'https://example.com/model.obj';
    } else {
      $('targetLabel').textContent = '本地路径';
      $('ruleTarget').placeholder = '/storage/emulated/0/Download/model.obj';
    }
  }

  function fillFormFromSelected() {
    if (selectedRule >= 0 && rules[selectedRule]) {
      var r = rules[selectedRule];
      $('ruleName').value = r.name || '';
      $('ruleIds').value = (r.replace_ids || []).join(', ');
      $('ruleEnabled').checked = r.enabled !== false;
      formMode = r.mode || 'id';
      if (formMode === 'id') $('ruleTarget').value = r.with_id == null ? '' : String(r.with_id);
      else if (formMode === 'cdn') $('ruleTarget').value = r.cdn_url || '';
      else if (formMode === 'local') $('ruleTarget').value = r.local_path || '';
      else $('ruleTarget').value = '';
    } else {
      $('ruleName').value = '';
      $('ruleIds').value = '';
      $('ruleTarget').value = '';
      $('ruleEnabled').checked = true;
      formMode = 'id';
    }
    updateModeUi();
  }

  function parseIds(text) {
    var out = [];
    String(text || '').split(/[\s,;，；]+/).forEach(function (part) {
      if (!part || !/^\d+$/.test(part)) return;
      var n = Number(part);
      if (isFinite(n) && n > 80 && out.indexOf(n) < 0) out.push(n);
    });
    return out;
  }

  function collectRuleFromForm() {
    var ids = parseIds($('ruleIds').value);
    if (!ids.length) {
      toast('请输入有效的数字资产 ID（> 80）');
      return null;
    }
    var rule = {
      name: $('ruleName').value.trim() || '规则',
      replace_ids: ids,
      mode: formMode,
      enabled: $('ruleEnabled').checked,
      with_id: null,
      cdn_url: '',
      local_path: ''
    };
    var target = $('ruleTarget').value.trim();
    if (formMode === 'id') {
      if (!/^\d+$/.test(target) || Number(target) <= 80) {
        toast('替换 ID 必须是大于 80 的数字');
        return null;
      }
      rule.with_id = Number(target);
    } else if (formMode === 'cdn') {
      if (!target) {
        toast('请填写 CDN 链接');
        return null;
      }
      rule.cdn_url = target;
    } else if (formMode === 'local') {
      if (!target) {
        toast('请填写本地文件路径');
        return null;
      }
      rule.local_path = target;
    }
    return rule;
  }

  function saveCurrent() {
    if (!currentProfile) return false;
    return bridge.saveConfig(currentProfile, JSON.stringify(cfgJsonFromRules()));
  }

  function loadProfile(name, initial) {
    if (!initial && currentProfile) saveCurrent();
    currentProfile = name;
    state.selected = name;
    bridge.selectConfig(name);
    var raw = bridge.readConfig(name);
    var obj = {};
    try {
      obj = JSON.parse(raw || '{}');
    } catch (error) {
      obj = {};
    }
    rules = flattenCfg(obj);
    selectedRule = rules.length ? 0 : -1;
    renderProfileSelect();
    renderRules();
    fillFormFromSelected();
    updateRunTab();
  }

  function importCfgText(text) {
    var obj;
    try {
      obj = JSON.parse(text);
    } catch (error) {
      toast('JSON 解析失败：' + error.message);
      return;
    }
    if (!obj || !Array.isArray(obj.replacement_rules)) {
      toast('不是有效的 Fleasion cfg（缺少 replacement_rules 数组）');
      return;
    }
    var imported = flattenCfg(obj);
    rules = imported;
    selectedRule = imported.length ? 0 : -1;
    saveCurrent();
    renderRules();
    fillFormFromSelected();
    toast('已导入 ' + imported.length + ' 条规则');
  }

  function updateRunTab() {
    $('runDot').className = 'dot' + (state.running ? '' : ' off');
    $('runState').textContent = state.running ? (state.status || '运行中') : (state.status || '未启动');
    $('runTun').textContent = state.tun || '运行时自动检测';
    $('runUid').textContent = state.robloxUid || '未检测';
    $('runRoot').textContent = state.root ? '已授权' : '启动时请求';
    $('runCfg').textContent = currentProfile || '—';
    if (state.log !== lastLog) {
      lastLog = state.log;
      var view = $('logView');
      view.textContent = state.log || '启动代理后，日志会显示在这里…';
      view.scrollTop = view.scrollHeight;
    }
  }

  function poll() {
    var s = readHost();
    if (!s || typeof s !== 'object') return;
    state.running = !!s.running;
    state.status = s.status || state.status;
    state.log = s.log || '';
    state.root = !!s.root;
    state.robloxUid = s.robloxUid || state.robloxUid;
    state.tun = s.tun || state.tun;
    updateRunTab();
  }

  function flagText(value) {
    if (value === true) return 'True';
    if (value === false) return 'False';
    if (value === null || value === undefined) return '';
    return String(value);
  }

  function normalizeFflags(raw) {
    var out = { enabled: false, flags: {} };
    if (!raw || typeof raw !== 'object') return out;
    var src = raw;
    if (raw.flags && typeof raw.flags === 'object') {
      out.enabled = raw.enabled === true;
      src = raw.flags;
    } else {
      out.enabled = true;
    }
    Object.keys(src).forEach(function (key) {
      var name = key.trim();
      if (!name) return;
      out.flags[name] = flagText(src[key]);
    });
    return out;
  }

  function renderFflags() {
    $('ffEnabled').checked = !!fflags.enabled;
    var box = $('ffList');
    var keys = Object.keys(fflags.flags);
    if (!keys.length) {
      box.innerHTML = '<div class="empty">还没有自定义 FastFlags，在下方添加。</div>';
      return;
    }
    var html = '';
    keys.forEach(function (key) {
      html += '<div class="ffrow" data-key="' + esc(key) + '">' +
        '<input class="ffk" value="' + esc(key) + '">' +
        '<input class="ffv" value="' + esc(fflags.flags[key]) + '">' +
        '<button class="ffdel" title="删除">×</button>' +
        '</div>';
    });
    box.innerHTML = html;
  }

  function saveFflags() {
    bridge.saveFflags(JSON.stringify({ enabled: !!fflags.enabled, flags: fflags.flags }));
  }

  function normalizeMirror(raw) {
    var out = { enabled: true, prefix: 'https://gh-proxy.com/' };
    if (!raw || typeof raw !== 'object') return out;
    out.enabled = raw.enabled !== false;
    if (typeof raw.prefix === 'string') out.prefix = raw.prefix.trim();
    return out;
  }

  function renderMirror() {
    $('mirrorEnabled').checked = !!mirror.enabled;
    $('mirrorPrefix').value = mirror.prefix || '';
  }

  function saveMirror() {
    bridge.saveMirror(JSON.stringify({ enabled: !!mirror.enabled, prefix: mirror.prefix || '' }));
  }

  function switchTab(name) {
    var tabs = document.querySelectorAll('.tab');
    for (var i = 0; i < tabs.length; i++) {
      if (tabs[i].getAttribute('data-tab') === name) tabs[i].classList.add('active');
      else tabs[i].classList.remove('active');
    }
    var panels = document.querySelectorAll('.panel');
    for (var j = 0; j < panels.length; j++) {
      if (panels[j].id === 'tab-' + name) panels[j].classList.add('active');
      else panels[j].classList.remove('active');
    }
    if (name === 'run') updateRunTab();
  }

  function bind() {
    var tabs = document.querySelectorAll('.tab');
    for (var i = 0; i < tabs.length; i++) {
      (function (btn) {
        btn.addEventListener('click', function () { switchTab(btn.getAttribute('data-tab')); });
      })(tabs[i]);
    }

    $('modalOk').addEventListener('click', function () {
      var value = modalInputMode ? $('modalInput').value : '';
      var cb = modalOk;
      closeModal();
      if (cb) cb(value);
    });
    $('modalCancel').addEventListener('click', closeModal);

    $('profileSelect').addEventListener('change', function () {
      var next = $('profileSelect').value;
      if (!next || next === currentProfile) return;
      loadProfile(next, false);
    });

    $('btnNewProfile').addEventListener('click', function () {
      openModal({
        title: '新建配置方案', hint: '输入配置名称', input: true, value: '新配置', height: 44,
        onOk: function (value) {
          var name = String(value || '').replace(/\s+/g, ' ').trim();
          if (!name) { toast('名称不能为空'); return; }
          if (state.configs.indexOf(name) >= 0) { toast('已存在同名配置'); return; }
          bridge.saveConfig(name, JSON.stringify({ replacement_rules: [] }));
          refreshConfigs();
          loadProfile(name, false);
          toast('已新建：' + name);
        }
      });
    });

    $('btnDupProfile').addEventListener('click', function () {
      saveCurrent();
      openModal({
        title: '复制配置方案', hint: '输入新配置名称', input: true,
        value: (currentProfile || '配置') + '-副本', height: 44,
        onOk: function (value) {
          var name = String(value || '').replace(/\s+/g, ' ').trim();
          if (!name) { toast('名称不能为空'); return; }
          if (state.configs.indexOf(name) >= 0) { toast('已存在同名配置'); return; }
          var text = bridge.readConfig(currentProfile) || JSON.stringify(cfgJsonFromRules());
          bridge.saveConfig(name, text);
          refreshConfigs();
          loadProfile(name, true);
          toast('已复制为：' + name);
        }
      });
    });

    $('btnRenameProfile').addEventListener('click', function () {
      saveCurrent();
      var oldName = currentProfile;
      openModal({
        title: '重命名配置方案', hint: '输入新配置名称', input: true, value: oldName, height: 44,
        onOk: function (value) {
          var name = String(value || '').replace(/\s+/g, ' ').trim();
          if (!name || name === oldName) return;
          if (state.configs.indexOf(name) >= 0) { toast('已存在同名配置'); return; }
          var text = bridge.readConfig(oldName) || JSON.stringify(cfgJsonFromRules());
          bridge.saveConfig(name, text);
          bridge.deleteConfig(oldName);
          refreshConfigs();
          loadProfile(name, true);
          toast('已重命名为：' + name);
        }
      });
    });

    $('btnDeleteProfile').addEventListener('click', function () {
      if (!currentProfile) return;
      var name = currentProfile;
      openModal({
        title: '删除配置方案', hint: '确定删除「' + name + '」吗？', input: false,
        onOk: function () {
          bridge.deleteConfig(name);
          refreshConfigs();
          if (!state.configs.length) {
            bridge.saveConfig('Default', JSON.stringify(DEFAULT_CFG));
            bridge.selectConfig('Default');
            refreshConfigs();
          }
          loadProfile(state.configs[0] || 'Default', true);
          toast('已删除：' + name);
        }
      });
    });

    $('ruleRows').addEventListener('click', function (ev) {
      var row = ev.target.closest ? ev.target.closest('.trow') : null;
      if (!row) return;
      selectedRule = Number(row.getAttribute('data-index'));
      renderRules();
      fillFormFromSelected();
    });

    var chips = document.querySelectorAll('#modeChips .chip');
    for (var c = 0; c < chips.length; c++) {
      (function (chip) {
        chip.addEventListener('click', function () {
          formMode = chip.getAttribute('data-mode');
          updateModeUi();
        });
      })(chips[c]);
    }

    $('btnNewRule').addEventListener('click', function () {
      selectedRule = -1;
      renderRules();
      fillFormFromSelected();
      $('ruleName').focus();
    });

    $('btnUpdateRule').addEventListener('click', function () {
      var rule = collectRuleFromForm();
      if (!rule) return;
      if (selectedRule >= 0 && rules[selectedRule]) {
        rules[selectedRule] = rule;
      } else {
        rules.push(rule);
        selectedRule = rules.length - 1;
      }
      saveCurrent();
      renderRules();
      fillFormFromSelected();
      toast('规则已保存');
    });

    $('btnDeleteRule').addEventListener('click', function () {
      if (selectedRule < 0 || !rules[selectedRule]) { toast('请先选择一条规则'); return; }
      var idx = selectedRule;
      openModal({
        title: '删除规则', hint: '确定删除「' + (rules[idx].name || '规则') + '」吗？', input: false,
        onOk: function () {
          rules.splice(idx, 1);
          selectedRule = rules.length ? Math.min(idx, rules.length - 1) : -1;
          saveCurrent();
          renderRules();
          fillFormFromSelected();
          toast('规则已删除');
        }
      });
    });

    $('btnImportCfg').addEventListener('click', function () { $('cfgFile').click(); });
    $('cfgFile').addEventListener('change', function (ev) {
      var file = ev.target.files && ev.target.files[0];
      if (!file) return;
      var reader = new FileReader();
      reader.onload = function () {
        importCfgText(String(reader.result || ''));
        ev.target.value = '';
      };
      reader.onerror = function () { toast('读取文件失败'); ev.target.value = ''; };
      reader.readAsText(file);
    });
    $('btnPasteCfg').addEventListener('click', function () {
      openModal({
        title: '粘贴 cfg JSON', hint: '粘贴官方 Fleasion 配置文件内容', input: true, value: '', height: 250,
        onOk: importCfgText
      });
    });
    $('btnCopyCfg').addEventListener('click', function () {
      bridge.copyText(JSON.stringify(cfgJsonFromRules(), null, 2));
    });
    $('btnSaveCfg').addEventListener('click', function () {
      if (saveCurrent()) toast('已保存'); else toast('保存失败');
    });

    $('btnStart').addEventListener('click', function () {
      if (!currentProfile) { toast('请先创建或选择配置'); return; }
      saveCurrent();
      state.status = '正在启动…';
      updateRunTab();
      bridge.startProxy();
    });
    $('btnStop').addEventListener('click', function () {
      state.status = '正在停止…';
      updateRunTab();
      bridge.stopProxy();
    });
    $('btnClearLog').addEventListener('click', function () {
      bridge.clearLog();
      state.log = '';
      lastLog = null;
      updateRunTab();
    });

    $('ffEnabled').addEventListener('change', function () {
      fflags.enabled = $('ffEnabled').checked;
      saveFflags();
      toast(fflags.enabled ? '已启用 FastFlags（重启代理生效）' : '已关闭 FastFlags');
    });
    $('btnAddFf').addEventListener('click', function () {
      var key = $('ffKey').value.trim();
      var value = $('ffValue').value.trim() || 'True';
      if (!key) { toast('请输入 Flag 名称'); return; }
      fflags.flags[key] = value;
      saveFflags();
      renderFflags();
      $('ffKey').value = '';
      $('ffValue').value = '';
      toast('已添加');
    });
    $('ffList').addEventListener('change', function (ev) {
      var target = ev.target;
      var row = target.closest ? target.closest('.ffrow') : null;
      if (!row) return;
      var oldKey = row.getAttribute('data-key');
      var newKey = row.querySelector('.ffk').value.trim();
      var newValue = row.querySelector('.ffv').value.trim();
      if (!newKey) { toast('Flag 名称不能为空'); renderFflags(); return; }
      if (newKey !== oldKey && Object.prototype.hasOwnProperty.call(fflags.flags, newKey)) {
        toast('已存在同名 Flag');
        renderFflags();
        return;
      }
      delete fflags.flags[oldKey];
      fflags.flags[newKey] = newValue;
      saveFflags();
      renderFflags();
    });
    $('ffList').addEventListener('click', function (ev) {
      var target = ev.target;
      if (!target.classList || !target.classList.contains('ffdel')) return;
      var row = target.closest ? target.closest('.ffrow') : null;
      if (!row) return;
      delete fflags.flags[row.getAttribute('data-key')];
      saveFflags();
      renderFflags();
    });
    $('btnImportFf').addEventListener('click', function () {
      openModal({
        title: '导入 FFlags JSON',
        hint: '支持 {"enabled":true,"flags":{...}} 或直接是 {"Flag":"Value"} 对象',
        input: true, value: '', height: 230,
        onOk: function (value) {
          var obj;
          try {
            obj = JSON.parse(value);
          } catch (error) {
            toast('JSON 解析失败');
            return;
          }
          fflags = normalizeFflags(obj);
          saveFflags();
          renderFflags();
          toast('已导入 ' + Object.keys(fflags.flags).length + ' 个 Flag');
        }
      });
    });
    $('btnClearFf').addEventListener('click', function () {
      openModal({
        title: '清空 FastFlags', hint: '确定清空全部自定义 FastFlags 吗？', input: false,
        onOk: function () {
          fflags.flags = {};
          saveFflags();
          renderFflags();
          toast('已清空');
        }
      });
    });

    $('mirrorEnabled').addEventListener('change', function () {
      mirror.enabled = $('mirrorEnabled').checked;
      saveMirror();
      toast(mirror.enabled ? '已启用 CDN 镜像（重启代理生效）' : '已关闭 CDN 镜像（重启代理生效）');
    });
    var mirrorPresets = document.querySelectorAll('[data-mirror]');
    for (var mi = 0; mi < mirrorPresets.length; mi++) {
      (function (btn) {
        btn.addEventListener('click', function () {
          mirror.prefix = btn.getAttribute('data-mirror');
          $('mirrorPrefix').value = mirror.prefix;
          saveMirror();
          toast('已保存镜像地址（重启代理生效）');
        });
      })(mirrorPresets[mi]);
    }
    $('btnSaveMirror').addEventListener('click', function () {
      mirror.enabled = $('mirrorEnabled').checked;
      mirror.prefix = $('mirrorPrefix').value.trim();
      if (!mirror.prefix) { toast('请填写镜像地址'); return; }
      saveMirror();
      renderMirror();
      toast('镜像设置已保存（重启代理生效）');
    });
  }

  function init() {
    if (!bridge) {
      document.body.innerHTML = '<div style="padding:24px;color:#e5e7eb">此页面需要在 Fleasion Android App 内打开。</div>';
      return;
    }
    bind();
    var s = readHost();
    applyHost(s);
    if (!state.configs.length) {
      bridge.saveConfig('Default', JSON.stringify(DEFAULT_CFG));
      bridge.selectConfig('Default');
      refreshConfigs();
      state.selected = 'Default';
    }
    var name = (state.selected && state.configs.indexOf(state.selected) >= 0) ? state.selected : state.configs[0];
    currentProfile = name;
    bridge.selectConfig(name);
    loadProfile(name, true);
    fflags = normalizeFflags(s.fflags);
    renderFflags();
    mirror = normalizeMirror(s.mirror);
    renderMirror();
    updateRunTab();
    setInterval(poll, 800);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
