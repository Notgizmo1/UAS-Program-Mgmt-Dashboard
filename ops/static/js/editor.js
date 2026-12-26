/* Schedule editor. The server is the only store; success is shown only after a 2xx. */
(function () {
  'use strict';
  var O = window.Ops, el = O.el, add = O.add, clear = O.clear;
  var FIELDS = ['date', 'startTime', 'endTime', 'drone', 'mission', 'pilot', 'observer'];
  var editing = null, revision = null, flights = [], busy = false, timer = null;

  function $(id) { return document.getElementById(id); }
  function today() {
    var d = new Date();
    return d.getFullYear() + '-' + O.pad(d.getMonth() + 1) + '-' + O.pad(d.getDate());
  }
  function say(text, bad) {
    var m = $('message');
    m.textContent = text;
    m.className = bad ? 'error' : '';
    m.hidden = false;
    clearTimeout(timer);
    if (!bad) timer = setTimeout(function () { m.hidden = true; }, 4000);
  }

  function api(method, url, body) {
    var opts = { method: method, cache: 'no-store', headers: {} };
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    return fetch(url, opts).catch(function () {
      throw new Error('The server is not answering. Nothing was saved.');
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (data) {
        if (!r.ok) throw new Error(data.error || 'The server refused the request (HTTP ' + r.status + ').');
        return data;
      });
    });
  }

  function load(force) {
    return api('GET', '/api/schedule').then(function (data) {
      if (!force && data.revision === revision) return;
      revision = data.revision;
      flights = data.flights || [];
      draw();
    }).catch(function (e) {
      revision = null;
      clear($('list')).appendChild(el('p', null, 'Could not load the schedule. ' + (e.message || '').replace(' Nothing was saved.', '')));
    });
  }

  function draw() {
    var box = clear($('list'));
    if (!flights.length) { box.appendChild(el('p', null, 'No flights scheduled. Add one above.')); return; }
    flights.slice().sort(function (a, b) {
      return String(a.date).localeCompare(String(b.date)) || String(a.startTime || '').localeCompare(String(b.startTime || ''));
    }).forEach(function (f) {
      var card = el('div', 'flight');
      var time = f.startTime || f.endTime ? (f.startTime || '?') + '-' + (f.endTime || '?') : 'time not set';
      add(card, el('div', 'when', O.dayName(f.date) + ', ' + time),
        el('div', null, f.drone + ': ' + f.mission),
        el('div', 'crew', 'Pilot ' + f.pilot + ', observer ' + (f.observer || 'none')));
      var edit = el('button', 'quiet', 'Edit'), del = el('button', 'quiet', 'Delete');
      edit.type = del.type = 'button';
      edit.addEventListener('click', function () { startEdit(f); });
      del.addEventListener('click', function () {
        if (!confirm('Delete ' + f.drone + ' on ' + O.dayName(f.date) + '?')) return;
        run(api('DELETE', '/api/flights/' + encodeURIComponent(f.id), {}), 'Flight deleted', function () {
          if (editing === f.id) reset();
        });
      });
      add(card, add(el('div', 'actions'), edit, del));
      box.appendChild(card);
    });
  }

  function run(promise, done, then) {
    if (busy) return;
    busy = true;
    $('save').disabled = true;
    promise.then(function (data) {
      say(typeof done === 'function' ? done(data) : done);
      if (then) then(data);
    }).catch(function (e) {
      say(e.message, true);
    }).then(function () {
      busy = false;
      $('save').disabled = false;
      return load(true);
    });
  }

  function startEdit(f) {
    editing = f.id;
    FIELDS.forEach(function (k) { $(k).value = f[k] || ''; });
    $('form-title').textContent = 'Edit flight';
    $('save').textContent = 'Save changes';
    $('cancel').hidden = false;
    $('form').scrollIntoView();
    $('date').focus();
  }
  function reset() {
    editing = null;
    $('form').reset();
    $('date').value = today();
    $('form-title').textContent = 'Add a flight';
    $('save').textContent = 'Add flight';
    $('cancel').hidden = true;
  }

  $('form').addEventListener('submit', function (e) {
    e.preventDefault();
    var f = {};
    FIELDS.forEach(function (k) { f[k] = $(k).value.trim(); });
    if (!f.drone || !f.mission || !f.pilot) { say('Drone, mission and pilot cannot be blank.', true); return; }
    if (editing) run(api('PUT', '/api/flights/' + encodeURIComponent(editing), f), 'Changes saved', reset);
    else run(api('POST', '/api/flights', f), 'Flight added', reset);
  });
  $('cancel').addEventListener('click', reset);

  $('clear').addEventListener('click', function () {
    if (!confirm('Clear ALL ' + flights.length + ' flights for everyone? This cannot be undone.')) return;
    run(api('POST', '/api/flights/clear', { confirm: 'CLEAR' }), 'Schedule cleared', reset);
  });

  function importText(text, then) {
    var list;
    try { list = JSON.parse(text); } catch (e) { list = null; }
    if (!Array.isArray(list)) { say('That is not a list of flights. Paste the whole copied text.', true); return; }
    run(api('POST', '/api/flights/import', list), function (d) { return 'Imported ' + d.added + ', skipped ' + d.skipped; }, then);
  }
  $('import').addEventListener('click', function () {
    importText($('paste').value, function () { $('paste').value = ''; });
  });

  var legacy = null;
  try { legacy = localStorage.getItem('flights'); } catch (e) { legacy = null; }
  if (legacy) {
    var n = 0;
    try { var parsed = JSON.parse(legacy); n = Array.isArray(parsed) ? parsed.length : 0; } catch (e) { n = 0; }
    if (n) {
      $('legacy-text').textContent = 'This browser still holds ' + n + ' flights from the old editor.';
      $('legacy').hidden = false;
      $('legacy-import').addEventListener('click', function () {
        importText(legacy, function () {
          try { localStorage.setItem('flights-imported', legacy); localStorage.removeItem('flights'); } catch (e) { /* storage is optional */ }
          $('legacy').hidden = true;
        });
      });
    }
  }

  // Pick lists from the fleet records. Typing a new name still works.
  api('GET', '/api/fleet/options').then(function (data) {
    [['drone-names', data.drones], ['people-names', data.people]].forEach(function (pair) {
      var list = clear($(pair[0]));
      (pair[1] || []).forEach(function (name) { var o = el('option'); o.value = name; list.appendChild(o); });
    });
  }).catch(function () { /* the schedule works without them */ });

  reset();
  load(true);
  setInterval(function () { if (!busy) load(revision === null); }, 10000);
})();
