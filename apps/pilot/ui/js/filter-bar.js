/* The filter bar above a list (Penpot: comp / list, filter-bar): one behaviour for every list.
 *
 * Drawn are a search field, up to three pulldowns, a cards/list switch and a row of chips; a
 * screen hides what its list does not need. Chips are for a few fixed values (a state, a
 * kind), one at a time, the first one stands for all; a pulldown is for what grows (agents,
 * flows, sources), its first entry stands for all. This file holds the choices and says when
 * one changed; what they mean for the rows is the screen's business.
 *
 *   var bar = window.filterBar(root, { search: 'Search runs', change: draw });
 *   bar.words()  the typed words, folded      bar.typed()  as typed      bar.clear()
 *   bar.pull(0, 'Flow', [['', 'All flows']], fn)   -> { value(), fill(list, chosen) }
 *   bar.chips({ list | of, change })               -> { value(), pick(v), fill(list), only(fn) } */
(function () {
  function qa(s, el) { return Array.prototype.slice.call(el.querySelectorAll(s)); }
  function fold(text) { return String(text || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, ''); }   // "uber" finds "Über"

  window.filterBar = function (root, o) {
    var field = root.querySelector('.input-field');
    field.type = 'search'; field.autocomplete = 'off'; field.spellcheck = false; field.setAttribute('aria-label', o.search);
    field.addEventListener('input', function () { o.change('search'); });
    field.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && field.value) { e.preventDefault(); field.value = ''; field.dispatchEvent(new Event('input', { bubbles: true })); }
    });

    function pull(n, name, options, change) {
      var el = qa('.bar > .select-pulldown:not(.is-hidden)', root)[n], menu = el.querySelector('.menu'), sample = el.querySelector('.option').cloneNode(true), now = '';
      el.querySelector('.field').setAttribute('aria-label', name);
      function fill(list, chosen) {
        var lit = null; menu.textContent = '';
        list.forEach(function (e, i) {
          var li = sample.cloneNode(true); li.dataset.value = e[0]; li.textContent = e[1]; li.classList.remove('is-selected'); li.setAttribute('aria-selected', 'false'); menu.appendChild(li);
          if (e[0] === chosen || (!i && !lit)) { lit = li; now = e[0]; }
        });
        window.selectPulldownSet(el, lit); el.title = lit && lit.textContent.length > 16 ? lit.textContent : '';   // a long name is cut
      }
      fill(options, options[0][0]);
      el.addEventListener('pulldown-change', function (e) { now = e.detail.value; el.title = e.detail.option.textContent; if (change) change(now); o.change('pull'); });
      return { fill: fill, value: function () { return now; } };
    }

    function chips(c) {   // of(chip): what a drawn chip stands for; or list: [value, words], the chips are made
      var row = root.querySelector('.select-chip-row'), sample = row.querySelector('.select-chip').cloneNode(true), now = '';
      function all() { return qa('.select-chip', row); }
      function of(chip) { return chip.dataset.value != null ? chip.dataset.value : c.of(chip.textContent.trim().toLowerCase()) || ''; }
      function pick(v) { now = v; all().forEach(function (chip) { chip.setAttribute('aria-pressed', String(of(chip) === now)); }); }
      function write(chip, words) {   // the words only: the tick beside them stays
        var text = document.createTreeWalker(chip, NodeFilter.SHOW_TEXT, { acceptNode: function (n) { return n.data.trim() ? 1 : 3; } }).nextNode();
        if (text) text.data = words; else chip.insertBefore(document.createTextNode(words), chip.firstChild);
      }
      function fill(list) {
        row.textContent = '';
        list.forEach(function (e) { var chip = sample.cloneNode(true); chip.dataset.value = e[0]; write(chip, e[1]); row.appendChild(chip); });
        pick(list.some(function (e) { return e[0] === now; }) ? now : '');
      }
      row.addEventListener('click', function (e) {   // one at a time; pressing the lit one again shows all
        var chip = e.target.closest('.select-chip'); if (!chip) return;
        e.stopPropagation(); pick(of(chip) === now ? '' : of(chip)); if (c.change) c.change(now); o.change('chips');
      });
      if (c.list) fill(c.list); else pick('');
      return { fill: fill, pick: pick, value: function () { return now; },
        only: function (has) { all().forEach(function (chip) { chip.classList.toggle('is-hidden', !!of(chip) && !has(of(chip))); }); } };
    }

    return { field: field, pull: pull, chips: chips, typed: function () { return field.value.trim(); }, clear: function () { field.value = ''; },
      words: function () { return fold(field.value).split(/\s+/).filter(Boolean); } };
  };
  window.filterBar.fold = fold;
})();
