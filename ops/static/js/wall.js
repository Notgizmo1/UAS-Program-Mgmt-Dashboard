/* Wall display. Shows what the server says; it never works out a verdict of its own. */
(function () {
  'use strict';
  var O = window.Ops, el = O.el, svg = O.svg, add = O.add, clear = O.clear, num = O.num;
  var POLL_MS = 30000, SCHEDULE_MS = 10000, SLIDE_MS = 12000, PAGE_MS = 10000, MAX_AGE_S = 90;
  var SAMPLE = /[?&]sample=1\b/.test(location.search);

  var state = null;          // last good /api/state
  var got = null;            // {age: seconds old on arrival, at: performance.now(), server: ms}
  var deadReason = 'The screen has not loaded any data yet.';
  var renderBroken = false;
  var scheduleRev = null;
  var flightPage = 0, slideIndex = 0, slides = [];
  var tz = O.zone('America/New_York', -300);

  function $(id) { return document.getElementById(id); }
  function ms(iso) { var t = Date.parse(iso); return isNaN(t) ? null : t; }
  function elapsed() { return got ? (performance.now() - got.at) / 1000 : 0; }
  /* Server time now, carried forward with the monotonic clock so a Pi clock jump cannot hide staleness. */
  function serverNow() { return got ? got.server + elapsed() * 1000 : Date.now(); }
  function source(id) { return (state && state.sources && state.sources[id]) || null; }
  function usable(id) { var s = source(id); return !!(s && s.enabled && !s.stale && s.data_time); }

  /* ---------- liveness ---------- */
  function checkAlive() {
    var why = null;
    if (renderBroken) why = 'This screen hit a display error.';
    else if (deadReason) why = deadReason;
    else if (!got) why = 'No data received.';
    else if (!SAMPLE && got.age + elapsed() > MAX_AGE_S) why = 'The data is more than 90 seconds old.';
    document.body.classList.toggle('dead', !!why);
    if (why) {
      $('blackout-why').textContent = why;
      $('blackout-since').textContent = got ? 'Last good update ' + O.age(got.age + elapsed()) + ' ago' : '';
      if (state) renderDeadVerdict();
    }
    return !why;
  }
  function renderDeadVerdict() {
    var box = clear($('verdict'));
    box.className = 'panel v-unknown';
    add(box, el('div', 'v-word', 'NO DATA'));
  }

  /* ---------- polling ---------- */
  function fetchJson(url) {
    var ctl = new AbortController();
    var timer = setTimeout(function () { ctl.abort(); }, 10000);
    return fetch(url, { cache: 'no-store', signal: ctl.signal }).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      var date = Date.parse(r.headers.get('Date') || '');
      return r.json().then(function (body) { clearTimeout(timer); return { body: body, date: date }; });
    }).catch(function (e) { clearTimeout(timer); throw e; });
  }

  var polling = false;
  function poll() {
    if (polling) return;
    polling = true;
    fetchJson(SAMPLE ? '/static/sample.json' : '/api/state').then(function (res) {
      var s = res.body, made = s && ms(s.generated_at);
      if (!s || s.schema !== 2 || made === null || !s.verdict || !s.sources) throw new Error('bad state');
      var server = SAMPLE ? made : (isNaN(res.date) ? Date.now() : res.date);
      state = s;
      got = { age: Math.max(0, (server - made) / 1000), at: performance.now(), server: server };
      deadReason = null;
      render();
    }).catch(function (e) {
      deadReason = e && e.message === 'bad state' ? 'The server sent data this screen cannot read.' : 'The dashboard server is not answering.';
    }).then(function () { polling = false; checkAlive(); });
  }
  function pollSchedule() {
    if (SAMPLE) return;
    fetchJson('/api/schedule').then(function (res) {
      var rev = res.body.revision;
      if (scheduleRev !== null && rev !== scheduleRev) poll();
      scheduleRev = rev;
    }).catch(function () { /* the state poll reports server trouble */ });
  }

  function render() {
    try {
      tz = O.zone(state.site && state.site.timezone, state.clock && state.clock.utc_offset_min);
      renderHeader(); renderBanner(); renderVerdict(); renderAloft(); renderStations();
      renderOutlook(); renderWindows(); renderFleet(); renderFlights(); buildSlides(); renderSlide(); renderCounter(); renderFooter();
      $('sample-flag').hidden = !SAMPLE;
      document.body.classList.toggle('sample', SAMPLE);
      renderBroken = false;
    } catch (e) {
      renderBroken = true;
      if (window.console) console.error(e);
    }
  }

  /* ---------- header and banner ---------- */
  var SHORT = { metar: 'METAR', taf: 'TAF', pirep: 'PIREP', openmeteo: 'Model', openmeteo_models: 'Spread', nws_grid: 'NWS', alerts: 'Alerts', tfr: 'TFR', kp: 'Kp', hazards: 'AIRMET', airspace: 'Airsp', radar: 'Radar' };

  function renderHeader() {
    var site = state.site || {}, links = state.links || {};
    $('team').textContent = site.team_name || 'UAS ops';
    $('editor-url').textContent = links.editor_url ? 'Edit: ' + String(links.editor_url).replace(/^https?:\/\//, '') : (site.name || '');
    var logo = $('logo');
    if (links.logo_url && logo.getAttribute('src') !== links.logo_url) {
      logo.onload = function () { logo.hidden = false; };
      logo.onerror = function () { logo.hidden = true; };
      logo.src = links.logo_url;
    }
    var sun = (state.now && state.now.sun) || {};
    $('sun').textContent = 'Rise ' + tz.hm(ms(sun.sunrise)) + '   Set ' + tz.hm(ms(sun.sunset)) + '   Dusk ' + tz.hm(ms(sun.civil_dusk));
    renderChips();
  }
  function renderChips() {
    var box = clear($('chips'));
    Object.keys(SHORT).forEach(function (id) {
      var s = source(id);
      if (!s) s = { enabled: true, stale: true, ok: false, age_s: null };
      var a = num(s.age_s) ? s.age_s + elapsed() : null;
      var stale = s.stale || a === null || (num(s.max_age_s) && a > s.max_age_s);
      var failed = !s.ok;
      var chip = el('div', 'chip');
      var mark, value;
      if (!s.enabled) { chip.className = 'chip off'; mark = '- '; value = 'off'; }
      else if (stale) { chip.className = 'chip bad' + (s.required ? ' required' : ''); mark = '\u2715 '; value = a === null ? 'none' : O.age(a); }
      else if (failed) { chip.className = 'chip bad'; mark = '! '; value = O.age(a); }
      else { mark = '\u2713 '; value = O.age(a); }
      add(chip, el('span', null, mark + SHORT[id]), el('span', null, value));
      box.appendChild(chip);
    });
  }
  function renderBanner() {
    var b = state.airspace && state.airspace.banner;
    var level = b && b.level === 'amber' ? 'amber' : 'red';
    var box = clear($('banner'));
    box.className = level;
    var text = (b && b.text) || 'Airspace data unavailable. Do not assume this site is clear to fly.';
    add(box, O.icon(level === 'amber' ? 'CAUTION' : 'NOGO', 36), el('span', null, text));
    box.style.fontSize = text.length > 125 ? '25px' : '';
  }

  /* ---------- verdict ---------- */
  function renderVerdict() {
    var v = state.verdict, meta = O.verdict(v.level), reasons = v.reasons || [];
    var box = clear($('verdict'));
    box.className = 'panel v-' + meta.cls;
    var head = add(el('div', 'v-head'), O.icon(v.level, 58), el('span', null, meta.prefix || 'Weather'));
    var word = el('div', 'v-word', meta.word);
    var list = el('div', 'v-reasons');
    var clockBad = state.clock && state.clock.ok === false;
    var all = reasons.slice();
    if (clockBad) all.unshift({ severity: 'unknown', text: state.clock.note || 'Screen clock is wrong' });
    if (!all.length) all = [{ severity: 'none', text: meta.cls === 'go' ? 'No weather limits exceeded' : 'No reason given' }];
    var rows = all.slice(0, 3).map(function (r) {
      var level = r.severity === 'nogo' ? 'NOGO' : r.severity === 'caution' ? 'CAUTION' : r.severity === 'none' ? (meta.cls === 'go' ? 'GO' : 'UNKNOWN') : 'UNKNOWN';
      var row = add(el('div', 'v-reason'), O.icon(level, 30), el('span', null, r.text));
      list.appendChild(row);
      return row;
    });
    var conf = v.confidence;
    var foot = add(el('div', 'v-foot'), el('span', 'more'), el('span', null, conf ? 'Confidence ' + conf.level + ' ' + conf.score : 'Confidence unknown'), el('span', null, 'Weather only'));
    add(box, head, word, list, foot);
    var room = box.clientWidth - 40;
    if (word.scrollWidth > room) word.style.transform = 'scaleX(' + (room / word.scrollWidth) + ')';
    var shown = rows.length;
    while (shown > 1 && list.scrollHeight > list.clientHeight) list.removeChild(rows[--shown]);
    var hidden = all.length - shown;
    foot.firstChild.textContent = hidden > 0 ? '+' + hidden + ' more' : '';
  }

  /* ---------- wind by height ---------- */
  function limits() {
    var l = state.limits || {};
    var fromServer = num(l.wind_caution_kt) && num(l.wind_nogo_kt);
    return { caution: fromServer ? l.wind_caution_kt : 15, nogo: fromServer ? l.wind_nogo_kt : 20, assumed: !fromServer };
  }
  function renderAloft() {
    var box = clear($('aloft'));
    var now = state.now, wind = now && now.wind;
    var old = !usable('openmeteo');
    add(box, add(el('div', 'title'), el('span', null, 'Wind by height now, kt'), el('small', old ? 'old' : null, old ? 'MODEL ' + modelAge() : 'model ' + modelAge() + ', arrows downwind')));
    var lim = limits();
    if (!wind) add(box, el('div', 'empty', 'No current wind data'));
    else {
      var levels = [['590 ft', wind.ft590, 'not counted'], ['400 ft', wind.ft400, ''], ['260 ft', wind.ft260, ''], ['Surface', wind.sfc, '']];
      var top = 30;
      levels.forEach(function (l) { if (l[1]) top = Math.max(top, num(l[1].spd) ? l[1].spd : 0, num(l[1].gust) ? l[1].gust : 0); });
      top = Math.ceil(top / 5) * 5;
      var W = 612, H = 252, x0 = 126, x1 = 400, rh = 56, y0 = 26;
      var s = svg('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img', 'aria-label': 'Wind speed by height' });
      var x = function (kt) { return x0 + (x1 - x0) * kt / top; };
      levels.forEach(function (l, i) {
        var y = y0 + i * rh, w = l[1], counted = !l[2];
        /* rows above the surface are model values: dimmed when the model is out of date */
        var g = svg('g', { opacity: old && i < 3 ? 0.35 : 1 });
        s.appendChild(g);
        g.appendChild(svg('text', { x: 0, y: y + (counted ? 34 : 26), style: 'font:700 30px var(--font);fill:var(--ink)' }, l[0]));
        if (!counted) g.appendChild(svg('text', { x: 0, y: y + 50, style: 'font:22px var(--font);fill:var(--muted)' }, l[2]));
        g.appendChild(svg('rect', { x: x0, y: y + 8, width: x1 - x0, height: 34, fill: '#0b1a2a' }));
        if (!w || !num(w.spd)) {
          g.appendChild(svg('text', { x: x0 + 10, y: y + 35, style: 'font:700 28px var(--font);fill:var(--caution)' }, 'No data'));
          return;
        }
        if (num(w.gust) && w.gust > w.spd) g.appendChild(svg('rect', { x: x(w.spd) + 2, y: y + 14, width: Math.max(1, x(w.gust) - x(w.spd) - 2), height: 22, fill: 'none', stroke: 'var(--ink)', 'stroke-width': 3 }));
        g.appendChild(svg('rect', { x: x0, y: y + 8, width: x(w.spd) - x0, height: 34, rx: 3, fill: counted ? '#dce8f2' : '#62798f' }));
        var speed = svg('text', { x: 412, y: y + 37, style: 'font:700 36px var(--font);fill:var(--ink)' }, O.round(w.spd));
        if (i === 3) speed.appendChild(svg('tspan', { style: 'font-size:28px;fill:var(--ink)' }, num(w.gust) ? ' G' + O.round(w.gust) : ' G?'));
        g.appendChild(speed);
        if (w.vrb) g.appendChild(svg('text', { x: 530, y: y + 35, style: 'font:26px var(--font);fill:var(--muted)' }, 'VRB'));
        else if (num(w.dir)) {
          g.appendChild(svg('path', { d: 'M0 13V-13M-8 3L0 13L8 3', transform: 'translate(528 ' + (y + 25) + ') rotate(' + w.dir + ')', fill: 'none', stroke: 'var(--ink)', 'stroke-width': 4 }));
          g.appendChild(svg('text', { x: 546, y: y + 35, style: 'font:26px var(--font);fill:var(--muted)' }, O.round(w.dir) + '\u00b0'));
        }
      });
      [[lim.caution, 'var(--caution)', '8 6'], [lim.nogo, '#ff6b74', '']].forEach(function (l) {
        s.appendChild(svg('line', { x1: x(l[0]), x2: x(l[0]), y1: y0, y2: H - 2, stroke: l[1], 'stroke-width': 3, 'stroke-dasharray': l[2] }));
        s.appendChild(svg('text', { x: x(l[0]), y: 21, 'text-anchor': 'middle', style: 'font:700 24px var(--font);fill:' + l[1] }, l[0]));
      });
      s.appendChild(svg('text', { x: x(lim.nogo) + 24, y: 21, style: 'font:22px var(--font);fill:var(--muted)' }, lim.assumed ? 'default limits' : 'limits'));
      box.appendChild(s);
    }
    var ag = state.agreement;
    add(box, el('div', 'note', ag ? ag.level + '. ' + ag.text : 'Model agreement unavailable'));
    add(box, el('div', 'note', state.bias ? state.bias.text : 'Forecast accuracy: not enough history yet'));
  }

  /* ---------- stations ---------- */
  function cloudText(st) {
    if (!st.clouds || !st.clouds.length) return num(st.ceiling_ft) ? 'Ceil ' + st.ceiling_ft : 'Clear';
    var c = st.clouds.filter(function (c) { return /BKN|OVC|VV/.test(c.cover); })[0] || st.clouds[0];
    return c.cover + (num(c.base_ft) ? ' ' + c.base_ft : '');
  }
  function renderStations() {
    var box = clear($('stations'));
    var obs = state.observations || {}, all = obs.stations || [];
    add(box, add(el('div', 'title'), el('span', null, 'Nearby stations'), el('small', null, 'observed')));
    var want = [obs.primary, 'KNFE', 'KNTU', 'KORF'], picked = [];
    want.forEach(function (id) {
      var st = all.filter(function (s) { return s.id === id; })[0];
      if (st && picked.indexOf(st) < 0 && picked.length < 3) picked.push(st);
    });
    all.forEach(function (st) { if (picked.indexOf(st) < 0 && picked.length < 3) picked.push(st); });
    if (!picked.length) add(box, el('div', 'empty', 'No station reports'));
    if (!obs.primary && picked.length) add(box, el('div', 'reminder', 'No current station report'));
    picked.forEach(function (st) {
      var at = ms(st.observed_at);
      var a = at === null ? null : (serverNow() - at) / 1000;
      var stale = st.stale || a === null || a > 75 * 60;
      var row = el('div', 'station' + (stale ? ' stale' : ''));
      var name = add(el('span'), el('b', null, st.id + ' '), el('span', null, (st.name || '') + (st.id === obs.primary ? ' (in use)' : '')));
      add(row, add(el('div', 'station-top'), name, el('span', null, a === null ? 'age unknown' : O.age(a) + ' old')));
      var main = el('div', 'station-main');
      if (stale) main.appendChild(el('span', null, '\u2715 Out of date, not used'));
      else {
        var wind = !num(st.wspd) ? 'Wind ?' : st.wspd === 0 ? 'Calm' :
          (st.vrb ? 'VRB ' : num(st.wdir) ? O.pad(st.wdir).replace(/^(\d\d)$/, '0$1') + '\u00b0 ' : '') + O.round(st.wspd) + (num(st.wgst) ? ' G' + O.round(st.wgst) : '') + ' kt';
        add(main, el('span', null, wind), el('span', null, num(st.vis_sm) ? O.round(st.vis_sm) + ' SM' : 'Vis ?'),
          el('span', null, cloudText(st)), el('span', null, (num(st.temp_c) ? O.round(st.temp_c) + '\u00b0C' : 'Temp ?')));
        if (st.wx) main.appendChild(el('span', null, st.wx));
      }
      add(row, main);
      box.appendChild(row);
    });
    var now = state.now || {};
    var spread = num(now.temp_c) && num(now.dewpoint_c) ? O.round(now.temp_c - now.dewpoint_c) + '\u00b0C' : '?';
    var facts = el('div', 'facts');
    [['Density alt', num(now.density_alt_ft) ? now.density_alt_ft + ' ft' : '?'], ['Dewpoint spread', spread],
      ['Altimeter', num(now.altimeter_hpa) ? (now.altimeter_hpa * 0.02953).toFixed(2) : '?'],
      ['Kp now / 24 h max', state.kp ? O.round(state.kp.current) + ' / ' + O.round(state.kp.max_24h) : '?']].forEach(function (f) {
      add(facts, add(el('div'), el('span', null, f[0]), el('b', null, f[1])));
    });
    add(box, facts, el('div', 'reminder', 'Winds aloft are model estimates. Test at 50, 100, 200 ft.'));
  }

  /* ---------- 72 hour outlook ---------- */
  function renderOutlook() {
    var box = clear($('outlook'));
    var legend = el('div', 'legend');
    [['', 'Surface gust'], ['aloft', 'Wind at 400 ft'], ['rain', 'Rain chance'], ['night', 'Night']].forEach(function (l) {
      add(legend, add(el('span'), el('i', l[0]), el('span', null, l[1])));
    });
    var old = !usable('openmeteo');
    add(box, add(el('div', 'title'), el('span', null, 'Next 72 hours, kt'), el('small', old ? 'old' : null, (old ? 'MODEL ' : 'model ') + modelAge()), legend));
    var hours = (state.outlook || []).filter(function (h) { return ms(h.t) !== null; });
    if (!hours.length) { add(box, el('div', 'empty', 'No forecast. Flyable hours are unknown.')); return; }

    var W = 1292, H = 244, x0 = 42, t0 = ms(hours[0].t), N = 72, cw = (W - x0) / N;
    var idx = function (h) { return Math.round((ms(h.t) - t0) / 3600000); };
    var X = function (i) { return x0 + i * cw; };
    var vy = 28, vh = 40, cy0 = 76, cy1 = 184, ry0 = 190, ry1 = 214;
    var lim = limits(), top = 30;
    hours.forEach(function (h) {
      var w = h.wind || {};
      if (w.sfc && num(w.sfc.gust)) top = Math.max(top, w.sfc.gust);
      if (w.ft400 && num(w.ft400.spd)) top = Math.max(top, w.ft400.spd);
    });
    top = Math.ceil(top / 10) * 10;
    var Y = function (kt) { return cy1 - (cy1 - cy0) * kt / top; };
    var s = svg('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img', 'aria-label': 'Verdict, wind and rain by hour for the next 72 hours' });

    var defs = svg('defs', {});
    function pattern(id, fill, draw) {
      var p = svg('pattern', { id: id, width: 10, height: 10, patternUnits: 'userSpaceOnUse' });
      p.appendChild(svg('rect', { width: 10, height: 10, fill: fill }));
      if (draw) p.appendChild(svg('path', draw));
      defs.appendChild(p);
    }
    pattern('p-go', '#2fc274');
    pattern('p-caution', '#ffbf1f', { d: 'M-2 2L2 -2M0 10L10 0M8 12L12 8', stroke: '#c98d00', 'stroke-width': 2.5 });
    pattern('p-nogo', '#d92632', { d: 'M0 10L10 0M0 0L10 10', stroke: '#8e121c', 'stroke-width': 2 });
    pattern('p-unknown', '#4a576b', { d: 'M5 3v4', stroke: '#9fb0c6', 'stroke-width': 2 });
    s.appendChild(defs);

    var byIndex = [];
    hours.forEach(function (h) { var i = idx(h); if (i >= 0 && i < N) byIndex[i] = h; });

    /* night shading and day labels */
    var lastDate = null;
    for (var i = 0; i < N; i++) {
      var t = t0 + i * 3600000, h = byIndex[i], date = tz.date(t), hr = tz.hour(t);
      if (h && h.light !== 'day') s.appendChild(svg('rect', { x: X(i), y: cy0 - 4, width: cw + 0.5, height: ry1 - cy0 + 4, fill: '#050c14', opacity: h.light === 'night' ? 0.85 : 0.5 }));
      if (date !== lastDate) {
        if (i > 0) s.appendChild(svg('line', { x1: X(i), x2: X(i), y1: 2, y2: ry1, stroke: 'var(--muted)', 'stroke-width': 2 }));
        var nextMidnight = 24 - hr;
        if (nextMidnight * cw > 120 && (N - i) * cw > 120) s.appendChild(svg('text', { x: X(i) + 6, y: 21, 'class': 'tick strong' }, i === 0 ? 'Today' : O.dayName(date)));
        lastDate = date;
      }
      if (hr % 6 === 0) s.appendChild(svg('text', { x: X(i), y: 238, 'text-anchor': i === 0 ? 'start' : 'middle', 'class': 'tick' }, O.pad(hr)));
    }

    /* verdict runs: colour, texture and a word or symbol */
    var start = 0, level = function (i) { return byIndex[i] ? byIndex[i].verdict : 'UNKNOWN'; };
    for (var j = 1; j <= N; j++) {
      if (j < N && level(j) === level(start)) continue;
      var meta = O.verdict(level(start)), w = (j - start) * cw;
      s.appendChild(svg('rect', { x: X(start) + 1, y: vy, width: w - 2, height: vh, fill: 'url(#p-' + meta.cls + ')' }));
      var label = w > 115 ? meta.short : w > 26 ? { go: '\u2713', caution: '!', nogo: '\u2715', unknown: '?' }[meta.cls] : '';
      if (label) {
        var cx = X(start) + w / 2, lw = label.length > 1 ? label.length * 13 + 16 : 24;
        s.appendChild(svg('rect', { x: cx - lw / 2, y: vy + 7, width: lw, height: 27, fill: '#07131f' }));
        s.appendChild(svg('text', { x: cx, y: vy + 29, 'text-anchor': 'middle', 'class': 'run-text', fill: '#fff' }, label));
      }
      start = j;
    }

    /* grid and limit lines */
    [0, top].forEach(function (kt) {
      s.appendChild(svg('line', { x1: x0, x2: W, y1: Y(kt), y2: Y(kt), stroke: 'var(--line)' }));
      s.appendChild(svg('text', { x: x0 - 8, y: Y(kt) + 8, 'text-anchor': 'end', 'class': 'tick' }, kt));
    });
    [[lim.caution, 'var(--caution)', '8 6', 18], [lim.nogo, '#ff6b74', '', -1]].forEach(function (l) {
      s.appendChild(svg('line', { x1: x0, x2: W, y1: Y(l[0]), y2: Y(l[0]), stroke: l[1], 'stroke-width': 2, 'stroke-dasharray': l[2] }));
      s.appendChild(svg('text', { x: x0 - 8, y: Y(l[0]) + l[3], 'text-anchor': 'end', 'class': 'tick', style: 'fill:' + l[1] }, l[0]));
    });

    /* wind lines break at missing values */
    function line(get, colour, dash) {
      var d = '', pen = false;
      for (var i = 0; i < N; i++) {
        var v = byIndex[i] && byIndex[i].wind ? get(byIndex[i].wind) : null;
        if (!num(v)) { pen = false; continue; }
        d += (pen ? 'L' : 'M') + (X(i) + cw / 2).toFixed(1) + ' ' + Y(v).toFixed(1);
        pen = true;
      }
      if (d) s.appendChild(svg('path', { d: d, fill: 'none', stroke: colour, 'stroke-width': 4, 'stroke-dasharray': dash, 'stroke-linejoin': 'round' }));
    }
    line(function (w) { return w.sfc ? w.sfc.gust : null; }, 'var(--gust)', '');
    line(function (w) { return w.ft400 ? w.ft400.spd : null; }, 'var(--aloft)', '10 5');

    /* rain lane: chance as bar height, 0 to 100 percent */
    s.appendChild(svg('line', { x1: x0, x2: W, y1: ry1, y2: ry1, stroke: 'var(--line)' }));
    s.appendChild(svg('text', { x: x0 - 8, y: ry1 - 2, 'text-anchor': 'end', 'class': 'tick' }, '%'));
    byIndex.forEach(function (h, i) {
      if (!h) return;
      if (!num(h.precip_prob)) { s.appendChild(svg('text', { x: X(i) + cw / 2, y: ry1 - 4, 'text-anchor': 'middle', 'class': 'tick' }, '?')); return; }
      var bh = (ry1 - ry0) * h.precip_prob / 100;
      if (num(h.precip_mm) && h.precip_mm > 0) bh = Math.max(bh, 3);
      if (bh > 0) s.appendChild(svg('rect', { x: X(i) + 2, y: ry1 - bh, width: cw - 4, height: bh, fill: '#7fb4d9' }));
    });

    var nx = x0 + Math.max(0, (serverNow() - t0) / 3600000) * cw;
    s.appendChild(svg('path', { d: 'M' + nx + ' ' + vy + 'V' + ry1, stroke: '#fff', 'stroke-width': 4 }));
    if (old) s.setAttribute('opacity', 0.35);
    box.appendChild(s);
  }
  function modelAge() {
    var s = source('openmeteo'), at = s && ms(s.data_time);
    var age = at === null || at === undefined ? 'age unknown' : O.age((serverNow() - at) / 1000) + ' old';
    return usable('openmeteo') ? age : 'OUT OF DATE, ' + age;
  }

  /* ---------- best windows ---------- */
  function badge(level) {
    var meta = O.verdict(level);
    return add(el('span', 'badge v-' + meta.cls), O.icon(level, 24), el('span', null, meta.short));
  }
  function renderWindows() {
    var box = clear($('windows'));
    add(box, add(el('div', 'title'), el('span', null, 'Best windows')));
    var today = tz.date(serverNow()), hours = state.outlook || [], wins = state.windows || [];
    for (var d = 0; d < 3; d++) {
      var date = O.addDays(today, d);
      var list = wins.filter(function (w) { return w.date === date && ms(w.end) > serverNow(); }).sort(function (a, b) { return a.rank - b.rank; });
      var row = el('div', 'day');
      var label = (d === 0 ? 'Today, ' : '') + O.dayName(date);
      var w = list[0];
      var detail = w ? 'gust ' + O.round(w.max_gust_kt) + ', margin ' + O.round(w.margin_kt) + ' kt, ' + (w.confidence ? w.confidence.level : '?') + ' conf' : '';
      add(row, add(el('div', 'day-head'), el('span', null, label), el('span', null, detail)));
      if (w) {
        add(row, add(el('div', 'win-main'), el('span', null, tz.hm(ms(w.start)) + ' - ' + tz.hm(ms(w.end))), badge(w.verdict), list.length > 1 ? el('span', 'win-sub', '+' + (list.length - 1) + ' more') : null));
      } else {
        var day = hours.filter(function (h) { return tz.date(ms(h.t)) === date && ms(h.t) + 3600000 > serverNow(); });
        var known = day.filter(function (h) { return h.verdict === 'GO' || h.verdict === 'CAUTION' || h.verdict === 'NOGO'; });
        var text = !day.length ? (d === 0 && hours.length ? 'No hours left today' : 'No forecast') :
          !known.length ? 'No data' : known.length < day.length ? 'None found, some hours missing' : 'No flyable window';
        add(row, el('div', 'win-none', text));
      }
      box.appendChild(row);
    }
  }

  /* ---------- fleet readiness: exceptions only ---------- */
  function fleetOn() { return !!(state.fleet && state.fleet.setup); }
  var FLEET_TAG = { expired: 'EXPIRED', down: 'DOWN', urgent: 'URGENT', limited: 'LIMITED', soon: 'SOON', unknown: '?' };
  function renderFleet() {
    var box = clear($('fleet'));
    var f = state.fleet || {};
    $('fleet').hidden = !fleetOn();
    $('bottom-row').classList.toggle('with-fleet', fleetOn());
    if (!fleetOn()) return;
    add(box, add(el('div', 'title'), el('span', null, 'Fleet and expiry')));
    if (f.error) {
      add(box, add(el('div', 'alarm'), el('b', null, 'NOT CHECKED'), el('span', null, f.error)));
      return;
    }
    var d = f.drones || {}, bat = f.batteries || {}, items = f.items || [];
    var counts = [d.ready + ' ready'];
    if (d.limited) counts.push(d.limited + ' limited');
    if (d.down) counts.push(d.down + ' down');
    if (d.unconfirmed) counts.push(d.unconfirmed + ' not confirmed');
    add(box, el('div', 'fleet-count', 'Drones: ' + counts.join(', ')));
    var sub2 = 'Batteries: ' + (bat.in_service || 0) + ' in service';
    if (bat.damaged) sub2 += ', ' + bat.damaged + ' damaged';
    if (bat.over_limit) sub2 += ', ' + bat.over_limit + ' at limit';
    if (f.not_recorded) sub2 += '. ' + f.not_recorded + ' dates not recorded';
    add(box, el('div', 'fleet-sub', sub2));
    var room = items.length > 4 ? 3 : 4;
    items.slice(0, room).forEach(function (i) {
      add(box, add(el('div', 'fleet-item ' + i.level), el('b', null, FLEET_TAG[i.level] || '?'), el('span', null, i.text)));
    });
    if (items.length > room) add(box, el('div', 'fleet-more', '+' + (items.length - room) + ' more in the fleet editor'));
    if (!items.length) add(box, el('div', 'fleet-more', f.not_recorded ? 'Nothing due among recorded dates' : 'Nothing down or due'));
  }

  /* ---------- flights ---------- */
  function renderFlights() {
    var box = clear($('flights'));
    var today = tz.date(serverNow());
    var list = O.upcoming(state.flights, today);
    var pages = Math.max(1, Math.ceil(list.length / 2));
    flightPage = flightPage % pages;
    var count = list.length + (list.length === 1 ? ' flight' : ' flights') + (pages > 1 ? ', page ' + (flightPage + 1) + ' of ' + pages : '');
    add(box, add(el('div', 'title'), el('span', null, 'Today and upcoming flights'), el('small', null, state.schedule_error ? '' : count)));
    if (state.schedule_error) {
      add(box, add(el('div', 'alarm'), el('b', null, 'SCHEDULE ERROR'), el('span', null, state.schedule_error)));
      return;
    }
    if (!list.length) { add(box, el('div', 'empty', 'No flights scheduled')); return; }
    list.slice(flightPage * 2, flightPage * 2 + 2).forEach(function (f) {
      var ready = f.readiness;
      var flagged = !!ready && ready.level !== 'ok' && f.status !== 'ENDED';
      var blocked = flagged && ready.level === 'blocked';
      var row = el('div', 'flight' + (flagged ? ' flagged' : ''));
      var b = f.status === 'ENDED' ? el('span', 'badge ended', 'Ended') :
        blocked ? el('span', 'badge v-nogo', 'DO NOT FLY') : badge(f.verdict || 'UNKNOWN');
      var when = (f.date === today ? 'Today' : O.dayName(f.date)) + ' ' + (f.startTime || '?') + '-' + (f.endTime || '?');
      var l1 = add(el('div', 'flight-l1'), el('b', null, when), el('span', null, f.drone || ''));
      var crew = (f.pilot || 'no pilot') + ' / ' + (f.observer || 'no obs.');
      var why = f.status === 'ENDED' || f.verdict === 'GO' ? '' : (f.summary || (f.reasons && f.reasons[0] && f.reasons[0].text) || '');
      // The badge shows the fleet block, so say what the weather is in words.
      if (blocked) why = 'Weather ' + O.verdict(f.verdict).short + (why ? ': ' + why : '');
      var text = add(el('div'), l1, el('div', 'flight-l2', crew));
      if (flagged) {
        var word = { blocked: 'DO NOT FLY', check: 'CHECK' }[ready.level] || 'NOT CONFIRMED';
        var first = (ready.flags && ready.flags[0] && ready.flags[0].text) || '';
        var more = ready.flags && ready.flags.length > 1 ? ' +' + (ready.flags.length - 1) : '';
        text.appendChild(add(el('div', 'flight-ready'), el('span', 'ready-tag ' + ready.level, (blocked ? '' : word + ': ') + first + more)));
      }
      var l3 = el('div', 'flight-l3');
      if (why) l3.appendChild(el('b', null, why));
      if (!flagged) l3.appendChild(el('span', null, f.mission || ''));
      text.appendChild(l3);
      text.style.minWidth = '0';
      add(row, b, text);
      box.appendChild(row);
    });
  }

  /* ---------- rotating panel ---------- */
  function chunk(list, n) {
    var out = [];
    for (var i = 0; i < list.length; i += n) out.push(list.slice(i, i + n));
    return out;
  }
  function when(t) { var v = ms(t); return v === null ? '?' : O.dayName(tz.date(v)) + ' ' + tz.hm(v); }
  function ageNote(id) {
    var s = source(id);
    if (!s || !s.data_time) return 'no data';
    return O.age((serverNow() - ms(s.data_time)) / 1000) + ' old' + (s.stale ? ', OUT OF DATE' : '');
  }
  function raw(text) { return el('div', 'raw', text); }
  function item(text, hot) { return el('div', 'item' + (hot ? ' hot' : ''), text); }

  function buildSlides() {
    var out = [];
    var links = state.links || {};
    var radar = source('radar');
    if (links.radar_url) {
      if (usable('radar')) out.push({ title: 'Radar KAKQ', note: ageNote('radar'), body: function (b) {
        var img = el('img', 'radar');
        img.alt = 'Radar loop';
        img.onerror = function () { clear(b).appendChild(el('div', 'empty', 'Radar image unavailable')); };
        img.src = links.radar_url + (SAMPLE ? '' : '?t=' + encodeURIComponent(radar.fetched_at || ''));
        b.appendChild(img);
      } });
    }

    var warn = [];
    ['alerts', 'tfr', 'hazards'].forEach(function (id) {
      var s = source(id);
      if (!usable(id) || !s.ok) warn.push(item((s && s.label || id) + ' check failed or out of date. This does not mean there are none.', true));
    });
    (state.alerts || []).forEach(function (a) { warn.push(item(a.event + ', ' + when(a.onset) + ' to ' + when(a.ends || a.expires), true)); });
    (state.hazards || []).forEach(function (h) { warn.push(item(String(h.kind || '').toUpperCase() + ' ' + (h.hazard || '') + ', ' + when(h.valid_from) + ' to ' + when(h.valid_to), true)); });
    var counted = (state.limits && state.limits.tfr_caution_states) || ['VA', 'NC'];
    (state.tfrs || []).forEach(function (t) {
      var advisory = t.manual_check && t.state && counted.indexOf(String(t.state).toUpperCase()) < 0;
      warn.push(item('TFR ' + (t.id || '') + ' ' + (t.type || '') + ': ' + (advisory ? t.state + ' advisory, not in verdict, check NOTAM, ' : t.manual_check ? 'check NOTAM, ' : num(t.distance_nm) ? O.round(t.distance_nm) + ' nm, ' : '') + (t.description || '')));
    });
    chunk(warn, fleetOn() ? 2 : 3).forEach(function (part) {
      out.push({ title: 'Alerts, hazards, TFRs', note: ageNote('alerts'), body: function (b) { part.forEach(function (n) { b.appendChild(n.cloneNode(true)); }); } });
    });

    (state.taf || []).forEach(function (t) {
      out.push({ title: 'TAF ' + t.station, note: 'issued ' + when(t.issued_at) + (t.stale ? ', OUT OF DATE' : ''), body: function (b) { b.appendChild(raw(t.raw)); fit(b); } });
    });
    var stations = (state.observations && state.observations.stations) || [];
    chunk(stations, 2).forEach(function (part) {
      out.push({ title: 'METAR raw', note: ageNote('metar'), body: function (b) {
        part.forEach(function (s) { b.appendChild(raw((s.stale ? '[OUT OF DATE] ' : '') + s.raw)); });
        fit(b);
      } });
    });

    var pireps = state.pireps || [];
    if (!usable('pirep')) out.push({ title: 'Pilot reports', note: ageNote('pirep'), body: function (b) { b.appendChild(item('Pilot reports unavailable. This does not mean there are none.', true)); } });
    else if (pireps.length) {
      var sorted = pireps.slice().sort(function (a, b) { return (num(b.wspd) - num(a.wspd)) || (b.low_alt - a.low_alt); }).slice(0, 5);
      chunk(sorted, 3).forEach(function (part) {
        out.push({ title: 'Pilot reports, ' + pireps.length + ' total', note: ageNote('pirep'), body: function (b) {
          part.forEach(function (p) {
            var row = item('');
            if (p.low_alt) row.appendChild(el('span', 'tag', 'LOW ALT'));
            var bits = [num(p.alt_ft_msl) ? p.alt_ft_msl + ' ft' : 'alt unknown'];
            if (num(p.wspd)) bits.push((num(p.wdir) ? p.wdir + '\u00b0 ' : '') + p.wspd + ' kt');
            if (p.turb) bits.push('turb ' + p.turb);
            if (p.icing) bits.push('ice ' + p.icing);
            if (num(p.distance_nm)) bits.push(O.round(p.distance_nm) + ' nm');
            bits.push(num(p.age_s) ? O.age(p.age_s + elapsed()) + ' old' : 'age unknown');
            row.appendChild(el('span', null, bits.join(', ')));
            b.appendChild(row);
          });
        } });
      });
    }

    var c = state.counter;
    if (c && (c.description || c.image_url)) out.push({ title: 'Last recorded incident', note: c.date_text || '', body: function (b) {
      var wrap = el('div', 'incident');
      if (c.image_url) {
        var img = el('img'); img.alt = c.image_caption || '';
        img.onerror = function () { img.hidden = true; };
        img.src = c.image_url;
        wrap.appendChild(img);
      }
      var text = el('div');
      [c.aircraft + (c.registration ? ' (' + c.registration + ')' : ''), c.location, c.description, c.casualties, c.image_url ? c.image_caption : ''].forEach(function (line) {
        if (line) text.appendChild(el('div', null, line));
      });
      add(wrap, text);
      b.appendChild(wrap);
    } });

    (state.procedures || []).forEach(function (p) {
      chunk(p.lines || [], 6).forEach(function (lines) {
        out.push({ title: p.title, note: 'procedure', body: function (b) { lines.forEach(function (l) { b.appendChild(item(l)); }); } });
      });
    });
    slides = out;
  }
  /* Raw reports are never cut off: shrink the type until the whole text shows. */
  function fit(body) {
    var size = 24;
    while (size > 17 && body.scrollHeight > body.clientHeight) {
      size -= 1;
      Array.prototype.forEach.call(body.children, function (n) { n.style.fontSize = size + 'px'; });
    }
  }
  function renderSlide() {
    var box = clear($('rotator'));
    if (!slides.length) { add(box, el('div', 'empty', 'Nothing more to show')); return; }
    slideIndex = slideIndex % slides.length;
    var s = slides[slideIndex];
    add(box, add(el('div', 'title'), el('span', null, s.title), el('small', null, s.note + '   ' + (slideIndex + 1) + '/' + slides.length)));
    var body = el('div', 'slide-body');
    box.appendChild(body);
    s.body(body);
  }

  /* ---------- day counter and footer ---------- */
  function renderCounter() {
    var box = clear($('counter'));
    var c = state.counter;
    if (!c || ms(c.since_utc) === null) { add(box, el('div', 'empty', 'Day counter not set')); return; }
    var date = String(c.date_text || '').replace(/^(\w{3})\w*/, '$1');
    add(box, el('div', 'c-title', c.title), el('div', 'c-days'), el('div', 'c-hms'));
    // With the fleet panel on screen this tile is narrow; the details stay in the rotating panel.
    if (!fleetOn()) {
      add(box, el('div', 'c-line', [date, c.location].filter(Boolean).join(', ')), el('div', 'c-line', c.aircraft), el('div', 'c-line', c.casualties));
    }
    tickCounter();
  }
  function tickCounter() {
    var c = state && state.counter, box = $('counter');
    var days = box.querySelector('.c-days');
    if (!c || !days) return;
    var s = Math.max(0, Math.floor((serverNow() - ms(c.since_utc)) / 1000));
    days.textContent = Math.floor(s / 86400);
    box.querySelector('.c-hms').textContent = fleetOn() ? 'days' : 'days  ' + O.pad(Math.floor(s / 3600) % 24) + 'h ' + O.pad(Math.floor(s / 60) % 60) + 'm ' + O.pad(s % 60) + 's';
  }
  function renderFooter() {
    $('footer').textContent = (state.attribution || []).join('.   ').replace(/\.\./g, '.') +
      '.   Verdict is weather only and is not airspace authorization.';
  }

  /* ---------- layout ---------- */
  var shift = 0;
  var SHIFTS = [[0, 0], [5, 2], [2, -3], [-5, -1], [-2, 3], [4, -2]];
  function layout() {
    var k = Math.min(window.innerWidth / 1920, window.innerHeight / 1080) * 0.992;
    var p = SHIFTS[shift % SHIFTS.length];
    $('stage').style.transform = 'translate(-50%, -50%) scale(' + k + ')';
    $('stage').style.translate = p[0] * k + 'px ' + p[1] * k + 'px';
  }

  /* ---------- timers ---------- */
  function tick() {
    var t = serverNow();
    var clock = clear($('clock'));
    clock.appendChild(document.createTextNode(tz.hms(t)));
    var z = new Date(t);
    clock.appendChild(el('span', null, O.pad(z.getUTCHours()) + ':' + O.pad(z.getUTCMinutes()) + 'Z'));
    if (checkAlive() && state) {
      try { tickCounter(); renderChips(); } catch (e) { renderBroken = true; checkAlive(); }
    }
  }
  function guard(fn) {
    return function () {
      try { fn(); } catch (e) { renderBroken = true; checkAlive(); }
    };
  }

  window.addEventListener('resize', layout);
  window.addEventListener('error', function () { renderBroken = true; checkAlive(); });
  layout();
  poll();
  setInterval(tick, 1000);
  setInterval(poll, POLL_MS);
  setInterval(pollSchedule, SCHEDULE_MS);
  setInterval(guard(function () { if (state && !deadReason) { slideIndex++; renderSlide(); } }), SLIDE_MS);
  setInterval(guard(function () { if (state && !deadReason) { flightPage++; renderFlights(); } }), PAGE_MS);
  setInterval(function () { shift++; layout(); }, 600000);
})();
