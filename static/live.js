// In-place updates for pages marked <main data-live>.
// Forms on those pages are sent in the background instead of reloading the page. The fresh
// page content then replaces the old content, and the open/expanded state is put back.
// Without JavaScript the forms still work as ordinary posts.
(function () {
  var latest = 0;

  function live() {
    return document.querySelector('main[data-live]');
  }

  // What is open right now, so it can be restored after the content is replaced.
  function capture() {
    var s = { tables: [], rows: [], kids: [] };
    document.querySelectorAll('details[data-table]').forEach(function (d) {
      if (d.open) s.tables.push(d.dataset.table);
    });
    document.querySelectorAll('tr.open[data-id]').forEach(function (r) {
      s.rows.push(r.dataset.id);
    });
    document.querySelectorAll('[data-kids]').forEach(function (b) {
      var rows = document.querySelectorAll('.kids-' + b.dataset.kids);
      if (rows.length && !rows[0].hidden) s.kids.push(b.dataset.kids);
    });
    return s;
  }

  function restore(s) {
    document.querySelectorAll('details[data-table]').forEach(function (d) {
      if (s.tables.indexOf(d.dataset.table) >= 0) d.open = true;
    });
    document.querySelectorAll('tr[data-id]').forEach(function (r) {
      if (s.rows.indexOf(r.dataset.id) >= 0) r.classList.add('open');
    });
    document.querySelectorAll('[data-kids]').forEach(function (b) {
      if (s.kids.indexOf(b.dataset.kids) < 0) return;
      document.querySelectorAll('.kids-' + b.dataset.kids).forEach(function (r) { r.hidden = false; });
      if (!b.dataset.keep) b.textContent = 'Hide';
    });
  }

  // Send a POST in the background and swap in the page it leads to.
  function send(url, data) {
    var mine = ++latest;
    var state = capture();
    var y = window.scrollY;
    fetch(url, {
      method: 'POST',
      body: new URLSearchParams(data),
      credentials: 'same-origin',
      headers: { Accept: 'text/html' }
    }).then(function (res) {
      if (new URL(res.url).pathname.indexOf('/login') === 0) {
        location.href = '/login';
        return null;
      }
      if (!res.ok) throw new Error('HTTP ' + res.status);
      return res.text().then(function (html) { return { html: html, url: res.url }; });
    }).then(function (r) {
      if (!r || mine !== latest) return; // a newer request has already been applied
      var doc = new DOMParser().parseFromString(r.html, 'text/html');
      var fresh = doc.querySelector('main[data-live]');
      var cur = live();
      if (!fresh || !cur) { location.href = r.url; return; }
      cur.innerHTML = fresh.innerHTML;
      document.title = doc.title;
      if (r.url !== location.href) history.replaceState(null, '', r.url);
      restore(state);
      window.scrollTo(0, y);
      var f = cur.querySelector('[autofocus]');
      if (f) f.focus();
    }).catch(function () {
      alert('That did not save. Check the connection and try again.');
    });
  }

  // Forms inside the live area.
  document.addEventListener('submit', function (e) {
    var f = e.target;
    if (e.defaultPrevented || !f.closest || !f.closest('main[data-live]')) return;
    e.preventDefault();
    send(f.getAttribute('action'), new FormData(f));
  });

  // Drag a want onto a table to move it there.
  function grip(e) { return e.target.closest ? e.target.closest('.grip') : null; }
  function table(e) { return e.target.closest ? e.target.closest('details[data-table]') : null; }

  document.addEventListener('dragstart', function (e) {
    var g = grip(e);
    if (!g || !live()) return;
    e.dataTransfer.setData('text/plain', g.dataset.id);
    e.dataTransfer.effectAllowed = 'move';
    g.closest('tr').classList.add('dragging');
  });
  document.addEventListener('dragend', function (e) {
    var g = grip(e);
    if (g) g.closest('tr').classList.remove('dragging');
  });
  document.addEventListener('dragover', function (e) {
    var d = table(e);
    if (!d || !live()) return;
    e.preventDefault();
    d.classList.add('drop');
  });
  document.addEventListener('dragleave', function (e) {
    var d = table(e);
    if (d) d.classList.remove('drop');
  });
  document.addEventListener('drop', function (e) {
    var d = table(e);
    if (!d || !live()) return;
    e.preventDefault();
    d.classList.remove('drop');
    var id = e.dataTransfer.getData('text/plain');
    if (!/^\d+$/.test(id)) return;
    send('/want/' + id + '/move', { category: d.dataset.table });
  });
})();
