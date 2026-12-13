// An Option: Ripken Experience. Fills in the live numbers from
// data/ripken.json, which a daily GitHub Action (tools/check_ripken.py)
// refreshes from Ripken's own pages and each week's EventConnect hotel list.
// If the file can't load, the numbers typed into index.html stay as they are.
(function () {
  var section = document.getElementById('trip');
  if (!section || !window.fetch) return;

  var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  var today = new Date(); today.setHours(0, 0, 0, 0);

  function day(iso) { return new Date(iso + 'T00:00:00'); }
  function short(iso) { var d = day(iso); return MONTHS[d.getMonth()] + ' ' + d.getDate(); }
  function span(a, b) {
    var x = day(a), y = day(b);
    return x.getMonth() === y.getMonth() ? short(a) + ' – ' + y.getDate() : short(a) + ' – ' + short(b);
  }
  function money(n) { return '$' + Number(n).toLocaleString('en-US'); }
  function set(key, text) {
    section.querySelectorAll('[data-r="' + key + '"]').forEach(function (el) { el.textContent = text; });
  }
  function esc(s) {
    return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; });
  }

  function render(d) {
    var f = d.facts || {}, weeks = d.weeks || [];

    if (f.deposit) ['deposit', 'deposit-2', 'deposit-3'].forEach(function (k) { set(k, money(f.deposit)); });
    if (f.rosterMinimum) set('roster', f.rosterMinimum + ' people');

    if (f.price12U) {
      set('price', money(f.price12U));
      set('price-2', money(f.price12U));
      var exp = f.price12UExpiresISO;
      if (exp && day(exp) >= today) {
        set('price-note', 'Until ' + short(exp) + ', then probably $' + (f.price12U + 25) + '–' + (f.price12U + 50));
        set('price-until', 'until ' + short(exp));
      } else if (exp) {
        set('price-note', 'The ' + short(exp) + ' deadline passed; check the new price');
        set('price-until', 'through ' + short(exp));
      }
    }

    if (weeks.length) {
      set('week-count', String(weeks.length));
      set('week-count-2', String(weeks.length));
      set('week-span', span(weeks[0].start, weeks[weeks.length - 1].end) + ', ' + weeks[0].start.slice(0, 4));
      var cheap = weeks.map(function (w) { return w.hotels && w.hotels.cheapest; }).filter(Boolean);
      if (cheap.length) set('hotel-from', 'From ' + money(Math.min.apply(null, cheap)));
    }

    var grid = document.getElementById('trip-weeks');
    var detail = document.getElementById('trip-week-detail');
    if (grid && detail && weeks.length) {
      var live = weeks.filter(function (w) { return day(w.end) >= today && w.hotels && w.hotels.cheapest; });
      var low = live.length ? Math.min.apply(null, live.map(function (w) { return w.hotels.cheapest; })) : null;
      grid.innerHTML = weeks.map(function (w, i) {
        var h = w.hotels || {}, past = day(w.end) < today;
        var isLow = !past && low && h.cheapest === low;
        return '<button type="button" class="trip-chip' + (past ? ' past' : '') + (isLow ? ' low' : '') +
          '" data-i="' + i + '" aria-pressed="false"><span class="trip-chip-dates">' + span(w.start, w.end) +
          '</span><span class="trip-chip-price">' + (h.cheapest ? money(h.cheapest) : '—') + '</span></button>';
      }).join('');

      var show = function (i) {
        var w = weeks[i], h = w.hotels || {};
        grid.querySelectorAll('.trip-chip').forEach(function (b) {
          var on = +b.getAttribute('data-i') === i;
          b.classList.toggle('on', on);
          b.setAttribute('aria-pressed', on ? 'true' : 'false');
        });
        var bits = ['<strong>' + esc(w.name) + '</strong> · ' + span(w.start, w.end) + ', ' + w.start.slice(0, 4)];
        bits.push(h.cheapest ? 'hotels from <strong>' + money(h.cheapest) + '</strong>' +
          (h.cheapest === low ? ' (lowest of the summer)' : '') : 'hotel list not posted yet');
        if (h.firstCutoff) bits.push('hotel booking closes ' + (h.firstCutoff === h.lastCutoff ? short(h.firstCutoff)
          : short(h.firstCutoff) + ' – ' + short(h.lastCutoff)));
        if (h.soldOut) bits.push(h.soldOut + ' of ' + h.count + ' hotels sold out');
        var links = [];
        if (w.registerUrl) links.push('<a href="' + esc(w.registerUrl) + '" target="_blank" rel="noopener">Register</a>');
        if (h.bookingUrl) links.push('<a href="' + esc(h.bookingUrl) + '" target="_blank" rel="noopener">Hotels</a>');
        detail.innerHTML = '<span class="trip-detail-text">' + bits.join(' · ') + '</span>' +
          '<span class="trip-week-links">' + links.join('') + '</span>';
      };
      grid.addEventListener('click', function (e) {
        var b = e.target.closest('.trip-chip');
        if (b) show(+b.getAttribute('data-i'));
      });
      var first = weeks.findIndex(function (w) { return day(w.end) >= today; });
      show(first < 0 ? 0 : first);
    }

    if (d.lastChecked) {
      var el = document.getElementById('trip-checked');
      el.textContent = 'Ripken’s prices, weeks and hotel lists are checked every day · last checked ' + short(d.lastChecked) +
        '. The team house details are from Dec 13 and aren’t checked automatically.';
      el.hidden = false;
    }
  }

  fetch('data/ripken.json?_=' + Date.now(), { cache: 'no-store' })
    .then(function (r) { return r.ok ? r.json() : null; })
    .then(function (d) { if (d) render(d); })
    .catch(function () {});
})();
