/* Fleet and expiry editor. The passcode is held in memory only. All text goes through textContent. */
(function () {
  'use strict';
  var O = window.Ops, el = O.el, add = O.add, clear = O.clear;
  var passcode = null, data = null, busy = false, timer = null;
  var forms = {};

  var SECTIONS = [
    { kind: 'drones', title: 'Drones', one: 'drone', fields: [
      { k: 'name', label: 'Name (as used on the schedule)', type: 'text', required: true },
      { k: 'status', label: 'Status', type: 'select', options: [['ready', 'Ready'], ['limited', 'Limited'], ['down', 'Down']] },
      { k: 'note', label: 'Why limited or down', type: 'text', max: 200 },
      { k: 'registration_expires', label: 'Registration expires', type: 'date' },
      { k: 'maintenance_due', label: 'Next maintenance due', type: 'date' }] },
    { kind: 'batteries', title: 'Batteries', one: 'battery', fields: [
      { k: 'name', label: 'Battery label', type: 'text', required: true },
      { k: 'condition', label: 'Condition', type: 'select', options: [['in_service', 'In service'], ['damaged', 'Damaged'], ['retired', 'Retired']] },
      { k: 'cycles', label: 'Cycle count', type: 'number' },
      { k: 'cycle_limit', label: 'Cycle limit (optional)', type: 'number' },
      { k: 'note', label: 'Note', type: 'text', max: 200 }] },
    { kind: 'people', title: 'People', one: 'person', fields: [
      { k: 'name', label: 'Name (as used on the schedule)', type: 'text', required: true },
      { k: 'items', label: 'Certificates and training', type: 'items' }] },
    { kind: 'program', title: 'Program: authorizations and waivers', one: 'item', fields: [
      { k: 'name', label: 'Name', type: 'text', required: true },
      { k: 'expires', label: 'Expires', type: 'date' }] }
  ];

  function $(id) { return document.getElementById(id); }
  function say(text, bad) {
    var m = $('message');
    m.textContent = text;
    m.className = bad ? 'error' : '';
    m.hidden = false;
    clearTimeout(timer);
    if (!bad) timer = setTimeout(function () { m.hidden = true; }, 4000);
  }

  function api(method, url, body) {
    var opts = { method: method, cache: 'no-store', headers: { 'X-Fleet-Passcode': encodeURIComponent(passcode || '') } };
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    return fetch(url, opts).catch(function () {
      throw new Error('The server is not answering. Nothing was saved.');
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (out) {
        if (!r.ok) throw new Error(out.error || 'The server refused the request (HTTP ' + r.status + ').');
        return out;
      });
    });
  }

  function load() {
    return api('GET', '/api/fleet').then(function (out) {
      data = out;
      if (out.error) say(out.error, true);
      $('unlock').hidden = true;
      $('records').hidden = false;
      SECTIONS.forEach(drawList);
      drawHistory();
    });
  }

  function describe(kind, r) {
    function date(v) { return v ? O.dayName(v) + ' ' + v.slice(0, 4) : 'not recorded'; }
    if (kind === 'drones') return [r.status.toUpperCase() + (r.note ? ': ' + r.note : ''), 'Registration ' + date(r.registration_expires), 'Maintenance ' + date(r.maintenance_due)];
    if (kind === 'batteries') return [r.condition.replace('_', ' ') + (r.cycles === null ? ', cycles not recorded' : ', ' + r.cycles + ' cycles') + (r.cycle_limit === null ? '' : ' of ' + r.cycle_limit), r.note];
    if (kind === 'people') return r.items.length ? r.items.map(function (i) { return i.label + ': ' + date(i.expires); }) : ['Nothing recorded'];
    return ['Expires ' + date(r.expires)];
  }

  function drawList(section) {
    var box = clear(forms[section.kind].list);
    var rows = data[section.kind] || [];
    if (!rows.length) box.appendChild(el('p', null, 'None recorded.'));
    rows.forEach(function (r) {
      var card = el('div', 'flight');
      add(card, el('div', 'when', r.name));
      describe(section.kind, r).forEach(function (line) { if (line) card.appendChild(el('div', 'crew', line)); });
      var edit = el('button', 'quiet', 'Edit'), del = el('button', 'quiet', 'Delete');
      edit.type = del.type = 'button';
      edit.addEventListener('click', function () { fill(section, r); });
      del.addEventListener('click', function () {
        if (!confirm('Delete ' + r.name + '?')) return;
        run(api('DELETE', '/api/fleet/' + section.kind + '/' + encodeURIComponent(r.id), { by: $('by').value, version: r.version }), 'Deleted', function () {
          if (forms[section.kind].editing === r.id) fill(section, null);
        });
      });
      add(card, add(el('div', 'actions'), edit, del));
      box.appendChild(card);
    });
  }

  function drawHistory() {
    var box = clear($('history'));
    if (!(data.history || []).length) { box.appendChild(el('p', null, 'No changes yet.')); return; }
    data.history.slice(0, 100).forEach(function (h) {
      var when = new Date(h.t);
      add(box, el('p', null, (isNaN(when) ? h.t : when.toLocaleString()) + ': ' + h.by + ' ' + h.action + ' ' + h.name + (h.detail ? ' (' + h.detail + ')' : '')));
    });
  }

  function itemRow(box, item) {
    var row = el('div', 'row-item');
    var label = el('input'), date = el('input'), remove = el('button', 'quiet', 'Remove');
    label.type = 'text'; label.maxLength = 80; label.placeholder = 'e.g. Part 107 recurrent'; label.value = item.label || '';
    label.setAttribute('aria-label', 'Certificate or training name');
    date.type = 'date'; date.value = item.expires || '';
    date.setAttribute('aria-label', 'Expires');
    remove.type = 'button';
    remove.addEventListener('click', function () { row.remove(); });
    add(row, label, date, remove);
    box.appendChild(row);
  }

  function fill(section, record) {
    var form = forms[section.kind];
    form.editing = record ? record.id : null;
    form.version = record ? record.version : null;
    form.node.reset();
    section.fields.forEach(function (f) {
      var input = form.inputs[f.k];
      if (f.type === 'items') {
        clear(input);
        ((record && record.items) || []).forEach(function (i) { itemRow(input, i); });
        return;
      }
      if (record) input.value = record[f.k] === null ? '' : record[f.k];
    });
    form.save.textContent = record ? 'Save changes' : 'Add ' + section.one;
    form.cancel.hidden = !record;
    form.card.open = form.card.open || !!record;
    if (record) form.node.scrollIntoView();
  }

  function read(section) {
    var form = forms[section.kind], out = {};
    section.fields.forEach(function (f) {
      var input = form.inputs[f.k];
      if (f.type === 'items') {
        out.items = Array.prototype.map.call(input.children, function (row) {
          var fields = row.querySelectorAll('input');
          return { label: fields[0].value.trim(), expires: fields[1].value };
        }).filter(function (i) { return i.label || i.expires; });
      } else out[f.k] = input.value.trim();
    });
    return out;
  }

  function run(promise, done, then, stale) {
    if (busy) return;
    busy = true;
    promise.then(function () {
      say(done);
      if (then) then();
    }).catch(function (e) {
      say(e.message, true);
      if (stale && e.message.indexOf('someone else changed') === 0) stale();
    }).then(function () {
      busy = false;
      return load().catch(function (e) { say(e.message, true); });
    });
  }

  function build(section) {
    var wrap = el('section');
    wrap.appendChild(el('h2', null, section.title));
    var list = el('div');
    var card = el('details', 'card');
    card.appendChild(el('summary', null, 'Add or edit a ' + section.one));
    var node = el('form'), inputs = {};
    section.fields.forEach(function (f) {
      var id = section.kind + '-' + f.k;
      var label = el('label', null, f.label);
      node.appendChild(label);
      var input;
      if (f.type === 'items') {
        input = el('div');
        var more = el('button', 'quiet', 'Add certificate or training');
        more.type = 'button';
        more.addEventListener('click', function () { if (input.children.length < 10) itemRow(input, {}); });
        add(node, input, more);
      } else {
        if (f.type === 'select') {
          input = el('select');
          f.options.forEach(function (o) { var opt = el('option', null, o[1]); opt.value = o[0]; input.appendChild(opt); });
        } else {
          input = el('input');
          input.type = f.type;
          if (f.type === 'text') input.maxLength = f.max || 80;
          if (f.type === 'number') { input.min = 0; input.step = 1; }
          input.required = !!f.required;
        }
        input.id = id;
        label.htmlFor = id;
        node.appendChild(input);
      }
      inputs[f.k] = input;
    });
    var save = el('button', null, 'Add ' + section.one), cancel = el('button', 'quiet', 'Cancel edit');
    save.type = 'submit';
    cancel.type = 'button';
    cancel.hidden = true;
    add(node, add(el('div', 'actions'), save, cancel));
    card.appendChild(node);
    add(wrap, list, card);
    $('sections').appendChild(wrap);
    forms[section.kind] = { node: node, inputs: inputs, list: list, card: card, save: save, cancel: cancel, editing: null };
    cancel.addEventListener('click', function () { fill(section, null); });
    node.addEventListener('submit', function (e) {
      e.preventDefault();
      var editing = forms[section.kind].editing;
      var url = '/api/fleet/' + section.kind + (editing ? '/' + encodeURIComponent(editing) : '');
      run(api(editing ? 'PUT' : 'POST', url, { by: $('by').value, version: forms[section.kind].version, record: read(section) }),
        editing ? 'Changes saved' : 'Added', function () { fill(section, null); },
        function () { fill(section, null); });
    });
  }

  SECTIONS.forEach(build);
  try { $('by').value = localStorage.getItem('fleet-by') || ''; } catch (e) { /* storage is optional */ }
  $('unlock').addEventListener('submit', function (e) {
    e.preventDefault();
    passcode = $('passcode').value;
    try { localStorage.setItem('fleet-by', $('by').value.trim()); } catch (err) { /* storage is optional */ }
    load().then(function () { $('passcode').value = ''; $('message').hidden = !data.error; })
      .catch(function (err) { passcode = null; say(err.message, true); });
  });
  $('lock').addEventListener('click', function () { location.reload(); });
})();
