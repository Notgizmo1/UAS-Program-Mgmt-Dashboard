/* Shared helpers for the wall and editor. All data reaches the DOM through textContent. */
(function () {
  'use strict';
  var SVGNS = 'http://www.w3.org/2000/svg';

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  }
  function svg(tag, attrs, text) {
    var n = document.createElementNS(SVGNS, tag);
    for (var k in attrs) n.setAttribute(k, attrs[k]);
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  }
  function clear(n) { while (n.firstChild) n.removeChild(n.firstChild); return n; }
  function add(parent) {
    for (var i = 1; i < arguments.length; i++) if (arguments[i]) parent.appendChild(arguments[i]);
    return parent;
  }

  var VERDICTS = {
    GO: { cls: 'go', word: 'GO', prefix: 'WX', short: 'GO' },
    CAUTION: { cls: 'caution', word: 'CAUTION', prefix: 'WX', short: 'CAUTION' },
    NOGO: { cls: 'nogo', word: 'NO-GO', prefix: 'WX', short: 'NO-GO' },
    UNKNOWN: { cls: 'unknown', word: 'NO DATA', prefix: '', short: 'NO DATA' }
  };
  /* Anything unrecognised is UNKNOWN, never GO. */
  function verdict(level) {
    return Object.prototype.hasOwnProperty.call(VERDICTS, level) ? VERDICTS[level] : VERDICTS.UNKNOWN;
  }

  /* Shape differs per verdict so colour is never the only cue. Uses currentColor. */
  function icon(level, size) {
    var v = verdict(level).cls;
    var s = svg('svg', { viewBox: '0 0 48 48', width: size, height: size, 'class': 'icon', 'aria-hidden': 'true' });
    var stroke = { fill: 'none', stroke: 'currentColor', 'stroke-width': 5, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' };
    function path(d) { var a = { d: d }; for (var k in stroke) a[k] = stroke[k]; s.appendChild(svg('path', a)); }
    if (v === 'go') { path('M24 4a20 20 0 1 0 .1 0z'); path('M14 25l7 7 13-15'); }
    else if (v === 'caution') { path('M24 5L45 42H3z'); path('M24 19v10'); path('M24 36v.5'); }
    else if (v === 'nogo') { path('M15 4h18l11 11v18L33 44H15L4 33V15z'); path('M16 16l16 16M32 16L16 32'); }
    else { path('M24 3l21 21-21 21L3 24z'); path('M18 19c1-8 13-7 12 0-1 4-6 4-6 9'); path('M24 35v.5'); }
    return s;
  }

  function num(x) { return typeof x === 'number' && isFinite(x); }
  function round(x) { return num(x) ? String(Math.round(x)) : '--'; }

  function age(seconds) {
    if (!num(seconds)) return 'never';
    var s = Math.max(0, Math.round(seconds));
    if (s < 90) return s + 's';
    if (s < 5400) return Math.round(s / 60) + 'm';
    if (s >= 36000 && s < 172800) return Math.floor(s / 3600) + 'h';
    if (s < 172800) return Math.floor(s / 3600) + 'h' + pad(Math.floor((s % 3600) / 60)) + 'm';
    return Math.floor(s / 86400) + 'd';
  }
  function pad(n) { return (n < 10 ? '0' : '') + n; }

  /* Calendar date "YYYY-MM-DD" shown as written: built and formatted in UTC so it never shifts. */
  function parseDate(ymd) {
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(ymd || '');
    return m ? new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])) : null;
  }
  function dayName(ymd) {
    var d = parseDate(ymd);
    if (!d) return 'No date';
    return ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'][d.getUTCDay()] + ' ' +
      ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][d.getUTCMonth()] + ' ' + d.getUTCDate();
  }
  function addDays(ymd, n) {
    var d = parseDate(ymd);
    d.setUTCDate(d.getUTCDate() + n);
    return d.getUTCFullYear() + '-' + pad(d.getUTCMonth() + 1) + '-' + pad(d.getUTCDate());
  }

  /* Flights from today on, plus any still in progress (one that crossed midnight). */
  function upcoming(flights, today) {
    return (flights || []).filter(function (f) { return f.status === 'IN_PROGRESS' || !f.date || f.date >= today; })
      .sort(function (a, b) { return ((a.status === 'ENDED') - (b.status === 'ENDED')) || String(a.date).localeCompare(String(b.date)) || String(a.startTime).localeCompare(String(b.startTime)); });
  }

  /* Time formatting in the site's zone. */
  function zone(timeZone, offsetMin) {
    var fmt = null;
    try {
      fmt = new Intl.DateTimeFormat('en-US', { timeZone: timeZone, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' });
    } catch (e) { fmt = null; }
    function parts(ms) {
      var o = {};
      if (fmt) {
        fmt.formatToParts(new Date(ms)).forEach(function (p) { o[p.type] = p.value; });
      } else {
        var d = new Date(ms + (offsetMin || 0) * 60000);
        o = { year: String(d.getUTCFullYear()), month: pad(d.getUTCMonth() + 1), day: pad(d.getUTCDate()), hour: pad(d.getUTCHours()), minute: pad(d.getUTCMinutes()), second: pad(d.getUTCSeconds()) };
      }
      return o;
    }
    return {
      hm: function (ms) { if (!num(ms)) return '--:--'; var p = parts(ms); return p.hour + ':' + p.minute; },
      hms: function (ms) { var p = parts(ms); return p.hour + ':' + p.minute + ':' + p.second; },
      hour: function (ms) { return +parts(ms).hour; },
      date: function (ms) { var p = parts(ms); return p.year + '-' + p.month + '-' + p.day; }
    };
  }

  window.Ops = { el: el, svg: svg, clear: clear, add: add, verdict: verdict, icon: icon, num: num, round: round, age: age, pad: pad, dayName: dayName, addDays: addDays, zone: zone, upcoming: upcoming };
})();
