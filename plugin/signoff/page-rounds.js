  // An item: the question, its text and pictures; the agent's recommendation and the cost in the margin (between the
  // question and the options when the window is narrow); then the options and the rest.
  function renderItem(ri, item, n) {
    var card = el('section', 'item');
    card.tabIndex = -1;  // j and k can land on a read-only item too
    card.dataset.item = item.id;
    var field = el('fieldset'), q = el('div', 'q'), fs = el('div', 'b');  // fs: everything under the margin
    var legend = el('legend');
    var h = el('h3');
    h.append(el('span', 'num', (n + 1) + '.'), document.createTextNode(item.title));
    if (item.blocking) h.append(' ', waitMark('badge warn', L.blocking));  // the space keeps the name two words apart
    legend.append(h);
    field.append(legend, q);
    if (item.settled) q.append(el('p', 'readonly-note settled', L.settledEarlier + ': ' + item.settled));
    if (item.settled && !rounds[ri].readonly) {  // folded until Change: a view, never saved
      var sw = el('span', 'sv', ' · '), sv = el('strong'), chg = el('button', '', L.change);
      sv.id = key(ri, item) + '-sv';
      fs.id = key(ri, item) + '-fold';
      chg.type = 'button';
      chg.setAttribute('aria-expanded', 'false');
      chg.setAttribute('aria-controls', fs.id);
      chg.addEventListener('click', function () {
        var open = !card.classList.toggle('folded');
        chg.setAttribute('aria-expanded', String(open));
        chg.textContent = open ? L.fold : L.change;
        settledLine(ri, item);
      });
      sw.append(sv);
      q.lastChild.append(sw, ' ', chg);
      card.classList.add('folded');
    }
    if (item.description_blocks) q.append(blocks(item.description_blocks, el('div', 'desc md'), 3));
    else if (item.description || item.description_md) q.append(linked(item.description || item.description_md, el('p', 'desc')));
    if (item.commands && item.commands.length) {  // to run before deciding: the inbox's code block, Copy and all
      var cmds = el('div', 'cmds');
      item.commands.forEach(function (c) {
        if (c.caption) cmds.append(el('p', 'cmd-cap', c.caption));
        cmds.append(codeBlock(c, true));
      });
      q.append(cmds);
    }
    if (item.images && item.images.length) {
      var shots = el('div', 'shots');
      item.images.forEach(function (img, k) { shots.append(media(ri, img, item, k)); });
      q.append(shots);
    }
    var rec = recList(item);
    if (rec.length || item.cost || item.stakes || item.irreversible) {
      var side = el('div', 'margin');
      if (item.stakes) {  // a fact chip, so its colour pairs are the facts'
        var st = el('p', 'stakes');
        st.append(waitMark('fact ' + STAKES[item.stakes][1], L['stakes_' + item.stakes], STAKES[item.stakes][0]));
        side.append(st);
      }
      if (rec.length) {
        side.append(el('p', 'm-head', L.agentRecommends), el('p', 'rec', rec.map(function (r) { return labelOf(item, r); }).join(', ')));
        var why = rec.length === 1 && item.options && item.options.filter(function (o) { return o.id === rec[0]; })[0];
        if (why && why.detail) side.append(el('p', 'm-why', why.detail));
      }
      if (item.cost) {
        var cost = el('p', 'cost');
        linked(item.cost, cost).prepend(el('strong', '', L.cost));
        side.append(cost);
      }
      if (item.irreversible) {
        var undo = el('p', 'cost');
        linked(item.irreversible, undo).prepend(el('strong', '', L.irreversible));
        side.append(undo);
      }
      field.append(side);
      card.classList.add('has-margin');
    }
    field.append(fs);
    if (item.select === 'many') fs.append(el('p', 'hint-many', L.many));
    var compare = !!item.criteria, rows = [];
    if (compare) {
      // Cards or Table: a view, not an answer, so it is not saved. Other and Skip stay below in both.
      var bar = el('div', 'view-bar'), seg = el('div', 'seg'), view = el('div');
      seg.setAttribute('role', 'group');
      seg.setAttribute('aria-label', L.view);
      view.hidden = true;
      var wrap = table(ri, item, rec), hint = el('p', 'scroll-hint', L.scrollHint);
      // The hint shows only while the table is wider than its box: measured again on every resize and view switch.
      var fitHint = function () { hint.hidden = wrap.scrollWidth <= wrap.clientWidth; };
      if (window.ResizeObserver) new ResizeObserver(fitHint).observe(wrap); else window.addEventListener('resize', fitHint);
      [['cards', L.cards], ['table', L.table]].forEach(function (v) {
        var b = el('button', '', v[1]);
        b.type = 'button';
        b.dataset.view = v[0];
        b.setAttribute('aria-pressed', String(v[0] === 'cards'));
        b.addEventListener('click', function () {
          view.hidden = v[0] !== 'table';
          rows.forEach(function (r) { r.hidden = !view.hidden; });
          Array.prototype.forEach.call(seg.children, function (x) { x.setAttribute('aria-pressed', String(x === b)); });
          fitHint();
        });
        seg.append(b);
      });
      bar.append(el('span', 'board-label', L.view), seg);
      view.append(wrap, hint);
      fs.append(bar, view);
    }
    if (item.select === 'number') fs.append(numberPick(ri, item));
    var choices = el('div', 'choices');
    (item.options || []).forEach(function (opt, k) {
      var row = choiceRow(ri, item, '-o' + k, opt.id, opt.label, opt.detail, rec.indexOf(opt.id) >= 0, k + 1);
      if (compare) row.lastChild.append(chips(item, opt));
      rows.push(row);
      choices.append(row);
    });
    if (item.other) {
      var row = choiceRow(ri, item, '-other', OTHER, L.other, '', false, choices.children.length + 1);
      var text = el('input', 'other-text');
      text.type = 'text';
      text.id = key(ri, item) + '-t';
      text.maxLength = MAX_TEXT;
      text.setAttribute('aria-label', L.otherText);
      text.dataset.round = ri;
      text.dataset.item = item.id;
      text.dataset.pick = key(ri, item) + '-other';  // typing here picks Other
      row.append(text);
      choices.append(row);
    }
    // A number item's Skip gets no digit key: the digits pick numbered options, and it has none.
    if (item.skippable) choices.append(choiceRow(ri, item, '-skip', SKIP, L.skip, '', false,
      item.select === 'number' ? 10 : choices.children.length + 1));
    fs.append(choices);
    if (compare && item.options.some(function (o) { return o.facts && Object.keys(o.facts).some(function (c) { return o.facts[c].tone; }); })) {
      fs.append(el('p', 'legend-line', L.legend));
    }
    // Notes are data: rows draw late. A saved one off its line shows apart, read only, and goes back as it came.
    var atts = (item.attachments || []).map(function (att) { return attLines(att.text || ''); });
    var got = rounds[ri].answers && rounds[ri].answers.answers[item.id], ro = rounds[ri].readonly;
    var notes = lineState[ri][item.id] = ((got && got.lines) || []).map(function (x) {
      var ls = atts[x.att] || [];
      return Object.assign({stale: !(x.line <= ls.length && cut(ls[x.line - 1]) === x.quote)}, x);
    });
    var full = el('p', 'hint lfull');
    function find(ai, at) { return notes.filter(function (x) { return x.att === ai && x.line === at && !x.stale; })[0]; }
    function limit() {
      var cap = notes.length >= MAX_LINE_NOTES;
      full.textContent = cap ? L.lnFull : L.lnHint;
      card.querySelectorAll('[data-line]').forEach(function (b) {
        b.disabled = cap && !find(+b.dataset.att, +b.dataset.line);
      });
      card.querySelectorAll('.att-lines').forEach(function (v) {  // one Tab stop each: an enabled number, else the table
        var s = v.querySelector('[tabindex="0"]:not(:disabled)') || v.querySelector('[data-line]:not(:disabled)');
        v.querySelectorAll('[tabindex="0"]').forEach(function (b) { b.tabIndex = -1; });
        if (s) s.tabIndex = 0, v.parentNode.dataset.stop = s.dataset.line;
        v.tabIndex = s ? -1 : 0;
      });
    }
    function shut() { return ro || closed[ri] || finished; }  // rows may be drawn after Done
    // The text the user would put in the line's place: a second field, filled with the line (a diff's without its
    // sign). Left as the line, or emptied, it says nothing. A line past the limit has none: cut, it would read as
    // the whole replacement.
    var diffs = {};
    function instead(x, name, b) {
      var box = el('div', 'instead'), open = el('button', 'link', L.lnSuggest), line = atts[x.att][x.line - 1];
      if (line.length > MAX_INSTEAD && !x.instead) return '';
      open.type = 'button';
      open.setAttribute('aria-label', L.lnSuggest + ': ' + name);
      function field() {
        var ta = el('textarea'), was;
        if (/\.(diff|patch)$/i.test(item.attachments[x.att].src)) {  // only a change or context row has a sign
          var rows = x.att in diffs ? diffs[x.att] : (diffs[x.att] = diffRows(atts[x.att]));
          if (rows) line = rows[x.line - 1][4];
        }
        ta.value = line;
        was = ta.value;  // as the field holds it: a lone CR in the line is a line break there
        if (x.instead) ta.value = x.instead;
        ta.maxLength = MAX_INSTEAD;
        ta.dataset.round = ri;
        ta.setAttribute('aria-label', L.lnInstead + ': ' + name);
        ta.addEventListener('input', function () {
          if (ta.value && ta.value !== was) x.instead = ta.value; else delete x.instead;
        });
        ta.addEventListener('keydown', function (e) { if (e.key === 'Escape') { e.preventDefault(); b.focus(); } });
        box.replaceChildren(el('p', '', L.lnInstead + ':'), ta);
        return ta;
      }
      if (x.instead) field();
      else box.append(open);
      open.addEventListener('click', function () { field().focus(); });
      return box;
    }
    function noteRow(x, b) {
      var row = el('div', 'lnote'), cell = el('div', 'mark-row'), name = fmt(L.lnNote, {n: x.line, f: item.attachments[x.att].src}), off = shut();
      if (b) row.setAttribute('role', 'row'), cell.setAttribute('role', 'cell');
      if (x.stale) {  // the quote in its own element: a planted one cannot finish Signoff's sentence
        var was = el('p', 'readonly-note', fmt(L.lnStale, {n: x.line}));
        was.append(' ', el('code', '', vis(x.quote)));
        cell.append(was);
      }
      if (off || x.stale) {
        cell.append(el('p', 'mark-text', x.comment));
        if (x.instead) cell.append(el('p', 'instead', L.lnInstead + ':'), el('pre', 'instead', x.instead));
      } else {
        var ta = el('textarea');  // not kept on x: it would hold a dropped box
        ta.value = x.comment;
        ta.maxLength = MAX_TEXT;
        ta.dataset.round = ri;
        ta.setAttribute('aria-label', name);
        ta.addEventListener('input', function () { x.comment = ta.value; });
        ta.addEventListener('keydown', function (e) { if (e.key === 'Escape') { e.preventDefault(); b.focus(); } });
        cell.append(ta);
      }
      if (!off) {
        var rm = el('button', '', L.remove);
        rm.setAttribute('aria-label', L.remove + ': ' + name);
        rm.addEventListener('click', function () {
          notes.splice(notes.indexOf(x), 1);
          row.remove();
          (b || card).focus();
          limit();
          if (x.comment || x.instead) later(ri, 250);  // an empty field was never saved
        });
        cell.append(rm);
        if (!x.stale) cell.append(instead(x, name, b));
      }
      row.append(cell);
      return row;
    }
    if (item.lines && !ro) fs.append(full), limit();
    // The agent's text files: a diff or noted lines as rows while open and shown; a .md one rendered from the
    // server's tree (HTML in it stays text), or as Lines, where its line notes are.
    (item.attachments || []).forEach(function (att, ai) {
      var box = el('details', 'attach'), sum = el('summary', '', att.caption || att.src);
      var lines = atts[ai], n = lines.length;
      var meta = [att.caption ? att.src : '', n ? (n === 1 ? L.line : fmt(L.lines, {n: n})) : ''];
      var diff = /\.(diff|patch)$/i.test(att.src), md = Array.isArray(att.blocks), ak = item.id + ' ' + ai;
      function view(e) {
        e.tabIndex = e.getAttribute('tabindex') || 0;  // it scrolls: the keyboard reaches it, or its numbers (pin)
        if (!e.getAttribute('role')) e.setAttribute('role', 'region');  // a name needs one; rows are a table already
        e.setAttribute('aria-label', fmt(L.attachText, {r: att.caption || att.src}));
        box.append(e);
        return e;
      }
      sum.append(el('span', 'attach-meta', meta.filter(Boolean).join(' · ')));
      box.append(sum);
      box.open = !!att.open || notes.some(function (x) { return x.att === ai && !x.stale; });
      function pin(tr, i, t) {  // the file's line, never the diff's
        var at = i + 1, off = shut(), b = el(off ? 'span' : 'button', '', String(at)), last = tr;
        if (!off) {
          b.dataset.att = ai;
          b.dataset.line = at;
          b.setAttribute('aria-label', fmt(L.lnNote, {n: at, f: att.src}));
          b.disabled = notes.length >= MAX_LINE_NOTES && !find(ai, at);
          // The Tab stop: the first enabled number from the kept line (box.dataset.stop); else the table's.
          if (at >= (+box.dataset.stop || 1) && !b.disabled && t.getAttribute('tabindex') != -1) b.tabIndex = 0, t.tabIndex = -1;
          else b.tabIndex = -1;
        }
        tr.firstChild.append(b);
        notes.forEach(function (x) {
          if (x.att !== ai || x.line !== at || x.stale) return;
          var r = noteRow(x, b);
          last.after(r);
          last = r;
        });
      }
      var doc, toLines, zoom;  // the rendered view, the line that says where the notes are, and Zoom
      function draw() {  // the view picked, each drawn when first shown; rows again after a hidden panel dropped them
        // Lines' view is looked up, never held: a dropped box of rows must be free to go.
        var asLines = !md || attState[ri][ak], rows = box.querySelector(':scope > .att-lines, :scope > pre');
        if (!asLines && !doc) doc = view(blocks(att.blocks, el('div', 'md att-md'), 3));  // an item's title is an h3
        if (doc) doc.hidden = asLines;
        if (zoom) zoom.hidden = asLines;  // Lines keeps the line notes; the reader is for reading
        if (asLines && !rows) {
          view(diff || item.lines ? lineBox(lines, diff && diffRows(lines), item.lines && pin) : el('pre', '', att.text));
        } else if (!asLines && rows) rows.remove();
        if (toLines) {
          var k = notes.filter(function (x) { return x.att === ai && !x.stale; }).length;
          toLines.hidden = asLines;
          toLines.firstChild.textContent = fmt(L.lnInLines, {n: k}) + ' ';
        }
      }
      function viewBar() {  // Rendered or Lines: a view, never saved
        // Rendered, unless a note is on this file's lines: those show in Lines only. Kept while the page is open.
        if (!(ak in attState[ri])) attState[ri][ak] = notes.some(function (x) { return x.att === ai && !x.stale; });
        var bar = el('div', 'view-bar att-bar'), seg = el('div', 'seg');
        seg.setAttribute('role', 'group');
        seg.setAttribute('aria-label', fmt(L.attView, {r: att.caption || att.src}));
        [[false, L.attDoc], [true, L.attLines]].forEach(function (v) {
          var b = el('button', '', v[1]);
          b.type = 'button';
          b.dataset.view = v[0] ? 'lines' : 'doc';
          b.setAttribute('aria-pressed', String(v[0] === attState[ri][ak]));
          b.addEventListener('click', function () {
            attState[ri][ak] = v[0];
            Array.prototype.forEach.call(seg.children, function (x) { x.setAttribute('aria-pressed', String(x === b)); });
            draw();
          });
          seg.append(b);
        });
        zoom = el('button', 'zoom', L.reader);
        zoom.type = 'button';
        zoom.setAttribute('aria-haspopup', 'dialog');
        zoom.setAttribute('aria-label', L.reader + ': ' + (att.caption || att.src));  // one per file
        zoom.hidden = attState[ri][ak];
        zoom.addEventListener('click', function () { openReader(att, zoom); });
        bar.append(seg, zoom);
        if (item.lines) {
          var go = el('button', 'link', L.lnToLines);
          go.type = 'button';
          go.addEventListener('click', function () { seg.lastChild.click(); seg.lastChild.focus(); });
          toLines = el('p', 'att-ln', '');
          toLines.append(el('span'), go);
          bar.append(toLines);
        }
        return bar;
      }
      if (md) box.append(viewBar());  // the server sends a tree with a text only
      else if (att.text !== undefined && /\.md$/i.test(att.src)) box.append(el('p', 'att-ln', L.mdTooBig));  // budget
      if (att.text === undefined) {
        box.append(el('p', 'attach-missing', fmt(L.attachMissing, {r: att.missing})));
      } else if (md || diff || item.lines) {
        // Setting open fires one toggle after render; a box in a hidden round waits for showRound's.
        box.addEventListener('toggle', function () {
          if (box.open && !box.closest('[hidden]')) draw();
        });
        box.addEventListener('click', function (e) {  // one listener: a box may hold 131k numbers
          var b = e.target.closest('[data-line]'), at = b && +b.dataset.line, x = b && find(ai, at), tr = b && b.closest('[role=row]');
          if (!b || shut()) return;
          if (!x) {
            notes.push(x = {att: ai, line: at, quote: cut(lines[at - 1]), comment: ''});
            tr.after(noteRow(x, b));
            limit();
          }
          tr.nextSibling.querySelector('textarea').focus();
        });
        box.addEventListener('focusin', function (e) {  // a line, not an element: rows are dropped
          var b = e.target, t = b.closest('.att-lines');
          if (!b.dataset.line) return;
          t.querySelectorAll('[data-line][tabindex="0"]').forEach(function (x) { x.tabIndex = -1; });
          b.tabIndex = 0, t.tabIndex = -1, box.dataset.stop = b.dataset.line;
        });
        box.addEventListener('keydown', function (e) {
          var b = e.target, n = !(e.ctrlKey || e.metaKey || e.altKey) && {ArrowUp: -1, ArrowDown: 1, PageUp: -15, PageDown: 15, Home: -1e9, End: 1e9}[e.key];
          var a = n && b.dataset.line && b.closest('.att-lines').querySelectorAll('[data-line]:not(:disabled)');
          if (a && a.length) e.preventDefault(), a[Math.max(0, Math.min(a.length - 1, [].indexOf.call(a, b) + n))].focus();
        });
      } else {
        view(el('pre', '', att.text));
      }
      fs.append(box);
      notes.forEach(function (x) { if (x.att === ai && x.stale) fs.append(noteRow(x)); });
    });
    if (item.marks) {
      var marks = el('div', 'mark-list');
      marks.append(el('p', 'clabel', L.marks));
      var holder = el('div');
      holder.id = key(ri, item) + '-marks';
      marks.append(holder);
      fs.append(marks);
    }
    // Private covers the item's text: comment, Other text, mark and line notes. No data-item and no name, so it is
    // never taken for one of the choices.
    var k = key(ri, item), lockable = item.comment || item.other || item.marks || item.lines;
    if (lockable && item.sensitive && !rounds[ri].readonly) {  // the hint asks for an untick, so only where one can
      var sens = el('p', 'sens');
      sens.append(el('strong', '', L.sensTitle), document.createTextNode(L.sens));
      fs.append(sens);
    }
    if (lockable) {
      var crow = el('div', 'crow');
      if (item.comment) {
        var cl = el('label', 'clabel', L.comment);
        cl.htmlFor = k + '-c';
        crow.append(cl);
      }
      var lock = el('label', 'lock-label'), p = el('input');
      p.type = 'checkbox';
      p.id = k + '-p';
      p.dataset.round = ri;
      p.setAttribute('aria-describedby', k + '-pn');
      p.addEventListener('change', function () { showPrivate(ri, item); });
      lock.append(p, document.createTextNode(L.privateLabel));
      crow.append(lock);
      fs.append(crow);
    }
    if (item.comment) {
      var ta = el('textarea');
      ta.id = k + '-c';
      ta.maxLength = MAX_TEXT;
      ta.dataset.round = ri;
      fs.append(ta);
    }
    if (lockable) {
      var note = el('p', 'lock-note', L.lockNote);
      note.id = k + '-pn';
      note.hidden = true;
      fs.append(note);
    }
    card.append(field);
    return card;
  }
  function isPrivate(ri, item) {
    var p = byId(key(ri, item) + '-p');
    return !!p && p.checked;
  }
  function showPrivate(ri, item) {
    var on = isPrivate(ri, item), ta = byId(key(ri, item) + '-c'), note = byId(key(ri, item) + '-pn');
    if (ta) ta.classList.toggle('private', on);
    if (note) note.hidden = !on;
  }

  function when(stamp) {
    try { return new Date(stamp).toLocaleString(root.lang); } catch (e) { return stamp; }
  }

  var panels = byId('panels'), tabs = byId('tabs'), outlineHead = el('h2', '', L.outline), outline = el('ol', 'navs outline');
  panels.addEventListener('focusin', function (e) {  // the sidebar marks the item you are in
    var n = itemCards().indexOf(e.target.closest('.item[data-item]'));
    if (n >= 0 && n !== cur[active]) {
      cur[active] = n;
      place();
      markOutline();
    }
  });
  var sources = rounds.map(function () { return {}; });
  var show = 'all';  // the summary's filter; kept here because the summary is rebuilt on most changes
  var blockSeen = null;  // the answers the single round's summary block was last built from
  function setChoice(ri, item, values) {
    inputs(ri, item).forEach(function (i) { i.checked = values.indexOf(i.value) >= 0; });
    if (mirrors[key(ri, item)]) mirrors[key(ri, item)]();
    // The restore and Accept all fire no change event.
    if (item.select !== 'number') return settledLine(ri, item);
    var n = values.filter(function (v) { return typeof v === 'number'; })[0];
    // Skipped: the slider still shows a value, the recommendation, for when Skip is unticked; read only, where
    // nothing can be unticked, no value at all.
    setNumber(ri, item, n !== undefined ? n : values.indexOf(SKIP) >= 0 && !rounds[ri].readonly ? item.recommended : null);
    settledLine(ri, item);
  }

  function renderPanel(ri) {
    if (byId('panel-' + ri)) return;
    var r = rounds[ri], d = r.decisions;
    var panel = el('section', 'rp');
    panel.id = 'panel-' + ri;
    if (historyMode || rounds.length > 1) panel.setAttribute('role', historyMode ? 'region' : 'tabpanel');  // one round has no tabs
    panels.append(panel);
    if (historyMode) {
      panel.setAttribute('aria-label', r.title || r.file);
      if (r.outcome) {
        var out = el('div', 'outcome');
        out.append(el('strong', '', L.outcome + ': '), document.createTextNode(r.outcome.line));
        out.append(el('span', 'outcome-log', fmt(L.logged, {log: r.outcome.log, date: r.outcome.date})));
        panel.append(out);
      }
      if (r.warning) panel.append(el('p', 'readonly-note warn', L.warning + ': ' + r.warning));
      if (r.error) {
        panel.append(el('p', 'readonly-note warn', L.error), el('pre', 'error-text', r.error));
        return;
      }
    }
    if (d.lang) panel.lang = String(d.lang).replace(/_/g, '-');
    if (d.context) panel.append(el('p', 'context', d.context));  // which session asks, in the agent's words
    if (r.readonly && r.answers && r.answers.done) panel.append(el('p', 'readonly-note', L.readonly + (r.saved ? ' ' + when(r.saved) : '')));
    if (!r.readonly && oldRound(r.opened)) panel.append(el('p', 'readonly-note warn old-note', L.oldNote));
    var group = null;
    d.items.forEach(function (item, n) {
      if (item.group && item.group !== group) panel.append(el('h2', 'group', item.group));
      group = item.group || group;
      panel.append(renderItem(ri, item, n));
    });
    var free = el('section', 'item tail');  // tail: Focus shows it after the last item
    var box = el('div');
    var fl = el('label', 'ftitle', d.free_text.title || L.anything);
    fl.htmlFor = 'r' + ri + '-free';
    var fta = el('textarea');
    fta.id = fl.htmlFor;
    fta.placeholder = d.free_text.placeholder || '';
    fta.maxLength = MAX_TEXT;
    fta.dataset.round = ri;
    box.append(fl, fta);
    free.append(box);
    panel.append(free);
    if (wizard && !r.readonly) {
      var row = el('div', 'accept-row tail');
      var state = el('p', 'accept-state');
      state.id = 'accept-state-' + ri;
      state.setAttribute('aria-live', 'polite');
      // The round's Accept sits in the key bar, so it is always in reach; the bar shows the open round's only.
      var accept = el('button', 'primary accept-round', L.acceptRound), accel = el('kbd', '', accelKeys);
      accel.setAttribute('aria-hidden', 'true');  // the key list says it
      accept.append(accel);
      accept.type = 'button';
      accept.id = 'accept-' + ri;
      accept.addEventListener('click', function () { acceptRound(ri); });
      row.append(state);
      panel.append(row);
      acceptSlot.append(accept);
    }
    if (!historyMode && !wizard && !r.readonly) {
      // One round: the summary sits above a second Done, so the last look and the click are together.
      var block = el('section', 'summary-block ss tail');
      block.id = 'summary-block';
      var rows = el('div');
      rows.id = 'summary-rows';
      var end = el('div', 'summary-done');
      var done2 = doneCopy();
      done2.id = 'done-block';
      end.append(el('p', 'ss-note', L.signNote), done2);
      block.append(el('h2', 'ss-title', L.summary), rows, end);
      panel.append(block);
    }

    // Restore the saved answers; an item without one starts at the recommendation.
    var saved = r.answers;
    d.items.forEach(function (item) {
      var a = saved && saved.answers[item.id];
      sources[ri][item.id] = (a && a.source) || (hasRec(item) ? 'recommended' : 'user');
      var chosen = a ? a.choice : (r.readonly ? null : item.recommended);
      setChoice(ri, item, chosen === undefined || chosen === null ? [] : (Array.isArray(chosen) ? chosen : [chosen]));
      var ta = byId(key(ri, item) + '-c');
      if (ta && a) ta.value = a.comment;
      var other = byId(key(ri, item) + '-t');
      if (other && a && a.other !== undefined) other.value = a.other;
      var p = byId(key(ri, item) + '-p');
      if (p) {
        p.checked = a ? !!a.private : !!item.sensitive;  // a saved answer says what the user chose
        showPrivate(ri, item);
      }
      if (item.marks) {
        markState[ri][item.id] = ((a && a.marks) || []).map(function (m) { return {image: m.image, box: m.box.slice(), comment: m.comment}; });
        drawMarks(ri, item);
        listMarks(ri, item);
      }
    });
    if (saved) byId('r' + ri + '-free').value = saved.free_text;
    drawBlock();
    if (r.readonly) {
      Array.prototype.forEach.call(panel.querySelectorAll('input, textarea'), function (i) { i.disabled = true; });
    } else if (saved) {
      status.textContent = L.resumed;
    }
  }

  function collect(ri, done) {
    var answers = {};
    rounds[ri].decisions.items.forEach(function (item) {
      var picked = picks(ri, item);
      var ta = byId(key(ri, item) + '-c');
      var a = {choice: item.select === 'many' ? picked : (picked.length ? picked[0] : null), comment: ta ? ta.value : '',
        source: sources[ri][item.id]};
      if (picked.indexOf(OTHER) >= 0) a.other = byId(key(ri, item) + '-t').value;
      if (item.marks) a.marks = marksOf(ri, item);
      if (item.lines) a.lines = noteList(ri, item).map(function (x) { 
        var n = {att: x.att, line: x.line, quote: x.quote, comment: x.comment};
        if (x.instead) n.instead = x.instead;
        return n;
      });
      if (isPrivate(ri, item)) a.private = true;
      answers[item.id] = a;
    });
    return {answers: answers, free_text: byId('r' + ri + '-free').value, done: !!done, accepted: wizard && accepted[ri],
      rev: rev[ri]};
  }

  var chain = Promise.resolve(), timer = null, dirty = {}, finished = false, closed = {};
  function clock() {
    try { return new Date().toLocaleTimeString(root.lang); } catch (e) { return new Date().toLocaleTimeString(); }
  }
  function send(ri, done, keepalive) {
    var sent = collect(ri, done);
    var body = JSON.stringify(sent);
    function failed() {
      // An acceptance the server did not store is not one: show the round as open again.
      if (sent.accepted && accepted[ri]) {
        accepted[ri] = false;
        refresh();
      }
      return false;
    }
    // keepalive bodies are capped at 64 KiB, counted in bytes
    var small = new TextEncoder().encode(body).length < 60000;
    return fetch('save/' + ri, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: body,
      keepalive: !!keepalive && small, credentials: 'omit', cache: 'no-store'})
      .then(function (r) {
        if (r.ok) {
          return r.json().then(function (j) { if (typeof j.rev === 'number') rev[ri] = j.rev; }, function () {})
            .then(function () {
              status.textContent = fmt(L.saved, {t: clock()});
              if (bannerWas) alarm(null);
              if (done) {
                closed[ri] = true;  // final on the server: stop taking edits that could no longer be saved
                Array.prototype.forEach.call(byId('panel-' + ri).querySelectorAll('input, textarea, .mark-tools button, .mark-row button, .n button, .lfull, .att-lines'), function (i) {
                  i.disabled = true;
                  if (i.tagName === 'P') i.hidden = true;  // the line-notes hint
                  else if (!i.type) i.tabIndex = 0;  // a box has nothing to press now
                });
              }
              return true;
            });
        }
        if (r.status === 400 || r.status === 409) {
          return r.text().then(function (m) {
            if (/another tab/.test(m)) {
              // Another tab saved this round since: say so where it cannot be missed.
              status.textContent = L.stale;
              bannerWas = null;  // no later save gives back an older banner over this one
              var banner = byId('banner');
              banner.textContent = L.stale;
              banner.classList.add('on');
            } else {
              status.textContent = /already done/.test(m) ? L.already : fmt(L.bad, {m: m.trim()});
              alarm(status.textContent);
            }
            return failed();
          });
        }
        status.textContent = r.status === 413 ? L.tooLarge : fmt(L.couldNot, {s: r.status});
        alarm(data.inbox && r.status === 404 ? L.inboxLost : status.textContent);  // the page token closed
        return failed();
      }, function () {
        status.textContent = L.offline;
        alarm(data.inbox ? L.inboxLost : L.offline);
        return failed();
      });
  }
  // A failed save shows in the banner too, not only in the quiet status line. The banner's own text (a held or an
  // orphan round, or none) comes back with the next save that goes through.
  var bannerWas = null;
  function alarm(text) {
    var banner = byId('banner');
    if (!bannerWas) bannerWas = {text: banner.textContent, on: banner.classList.contains('on')};
    if (text === null) {
      banner.textContent = bannerWas.text;
      banner.classList.toggle('on', bannerWas.on);
      bannerWas = null;
      return;
    }
    banner.textContent = text;
    banner.classList.add('on');
  }
  function save(keepalive) {
    clearTimeout(timer);
    var todo = Object.keys(dirty).map(Number);
    dirty = {};
    chain = chain.then(function () {
      return todo.reduce(function (p, ri) {
        return p.then(function () { return finished || closed[ri] ? false : send(ri, false, keepalive); });
      }, Promise.resolve());
    });
    return chain;
  }
  function later(ri, ms) {
    if (finished || historyMode) return;
    drawBlock();
    if (accepted[ri] && !rounds[ri].readonly) {  // any change, a comment too, undoes the acceptance
      accepted[ri] = false;
      changed[ri] = true;
      refresh();
    }
    clearTimeout(timer);
    dirty[ri] = true;
    status.textContent = L.saving;
    timer = setTimeout(save, ms);
  }

  var active = editable.length ? editable[0] : 0;
  var undo = rounds.map(function () { return null; });
  function label(undoing) {
    acceptButton.querySelector('.accept').hidden = undoing;
    acceptButton.querySelector('.undo').hidden = !undoing;
  }
  var project = String((historyMode ? data.root : data.project) || '');  // a folder name from the server, never a path
  byId('project').textContent = project;
  byId('project-line').hidden = !project;
  byId('old-round').textContent = L.oldRound;
  if (data.inbox) {  // a run's rounds opened from the inbox: the way back, and why they may be read only
    var back = el('a', 'back', '← ' + L.inbox);
    back.href = '../../';
    byId('project-line').before(back);
    if (data.held) {
      byId('banner').textContent = L.held;
      byId('banner').classList.add('on');
      doneButton.hidden = true;
    } else if (data.orphan) {
      byId('banner').textContent = L.orphan;  // the run that asked is gone; the round still takes answers
      byId('banner').classList.add('on');
    }
    // The inbox closes a page token after PAGE_IDLE without a request, and this page asks nothing while read: a look
    // at the list's count now and then keeps it open, and tells a lost inbox before a save does. Not on a run's own
    // page, whose idle timeout is part of its contract.
    var ping = function () {
      fetch('../../state', {credentials: 'omit', cache: 'no-store'}).then(function (r) {
        if (!r.ok && r.status !== 503) lostInbox();
        return r.text();  // read to its end, so the request is finished
      }, lostInbox).catch(function () {});
    };
    setInterval(ping, 60000);
    document.addEventListener('visibilitychange', function () {
      if (document.visibilityState === 'visible') ping();
    });
  }
  function lostInbox() {
    if (historyMode) showHeader({title: L.historyTitle, intro: L.historyIntro, notice: L.historyGoneInbox});
    else alarm(L.inboxLost);
  }
  // r: the round shown, whose opening time goes on the project line (the Summary and the past-decisions page: none).
  function showHeader(d, r) {
    var at = r && r.opened && new Date(r.opened), opened = byId('opened');
    opened.hidden = !at || isNaN(at);
    if (!opened.hidden) {
      var day;
      try {
        day = at.toLocaleString(root.lang, {month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit'});
      } catch (e) { day = r.opened; }
      var t = lasted(r.opened);
      opened.textContent = t === L.underMinute ? fmt(L.openedNow, {d: day}) : fmt(L.opened, {d: day, t: t});
      opened.dateTime = r.opened;
      opened.title = when(r.opened);
    }
    byId('old-round').hidden = opened.hidden || r.readonly || !oldRound(r.opened);
    byId('project-line').hidden = !project && opened.hidden;
    byId('title').textContent = d.title;
    document.title = project ? project + ' · ' + d.title : d.title;
    // intro-phone: shown at the top of main; the header has no room for it
    [byId('intro'), byId('intro-phone')].forEach(function (p) { p.replaceChildren(); linked(d.intro || '', p); });
    var notice = byId('notice');
    notice.replaceChildren();
    linked(d.notice || '', notice);
    notice.hidden = !d.notice;
  }

  if (historyMode) {
    // ---- The page of past decisions: a filterable list, and the chosen round read only ----
    [status, acceptButton, doneButton].forEach(function (b) { b.hidden = true; });
    var minutes = data.timeout;
    // Opened from the inbox, it closes with the tab: no terminal to stop it in.
    showHeader({title: L.historyTitle, intro: L.historyIntro, notice: data.inbox ? L.historyNoticeInbox
      : minutes ? fmt(L.historyNotice, {m: minutes}) : L.historyNoticeNever});
    sh.nav.append(byId('history'));
    byId('history').hidden = false;
    byId('h-text-label').textContent = L.search;
    byId('h-from-label').textContent = L.from;
    byId('h-from').placeholder = L.fromHint;
    var list = byId('h-list'), items = [];
    // What the search may match in the answers: the chosen options, the Other text, comments and marks, the free
    // text. The text of a private answer is left out, or a hit would give it away.
    function answerWords(r) {
      if (!r.answers) return [];
      var words = [r.answers.free_text];
      (r.decisions ? r.decisions.items : []).forEach(function (it) {
        var a = r.answers.answers[it.id];
        if (!a) return;
        var picked = Array.isArray(a.choice) ? a.choice : [a.choice];
        (it.options || []).forEach(function (o) { if (picked.indexOf(o.id) >= 0) words.push(o.label); });
        if (typeof a.choice === 'number') words.push(numText(it, a.choice));
        if (a.private === true) return;
        words.push(a.other, a.comment);
        (a.marks || []).concat(a.lines || []).forEach(function (m) { words.push(m.comment, m.instead); });
      });
      return words.filter(Boolean);
    }
    var choose = function (ri) {
      Array.prototype.forEach.call(panels.children, function (p) { if (p.id !== 'panel-' + ri) showPanel(p, false); });
      renderPanel(ri);
      showPanel(byId('panel-' + ri), true);
      items.forEach(function (b, i) { if (i === ri) b.setAttribute('aria-current', 'true'); else b.removeAttribute('aria-current'); });
      active = ri;
      mainEl.scrollTop = 0;
      if (sh.has('side-open')) {  // a narrow window: the drawer gives way to the round
        sh.closeSide(false);
        byId('panel-' + ri).tabIndex = -1;
        byId('panel-' + ri).focus();
      }
    };
    rounds.forEach(function (r, ri) {
      var li = el('li');
      var b = el('button', 'h-entry');
      b.type = 'button';
      var top = el('span', 'h-top');
      top.append(el('span', 'h-date', r.date), el('span', 'h-topic', r.topic + ' / ' + r.file));
      var name = el('span', 'h-title', r.title || r.file);
      if (r.tab && r.tab !== r.title) name.append(el('span', 'h-tab', r.tab));
      var st = el('span', 'h-status st-' + r.status, L['st_' + r.status]);
      b.append(top, name, st);
      if (r.warning) b.append(el('span', 'h-warn', '⚠ ' + L.warning));
      if (r.outcome) b.append(el('span', 'h-outcome', '→ ' + r.outcome.line));
      b.addEventListener('click', function () { choose(ri); });
      li.append(b);
      list.append(li);
      items.push(b);
      r.search = [r.title, r.tab, r.topic, r.file, r.outcome && r.outcome.line, r.error].concat(
        (r.decisions ? r.decisions.items : []).map(function (it) { return it.title; }), answerWords(r))
        .join(' ').toLowerCase();
    });
    var filter = function () {
      // From is ISO text like the dates in the list (2026, 2026-01 or 2026-01-31), not the viewer's regional format.
      var q = byId('h-text').value.trim().toLowerCase(), from = byId('h-from').value.trim(), shown = 0;
      rounds.forEach(function (r, ri) {
        var ok = (!q || r.search.indexOf(q) >= 0) && (!from || r.date >= from);
        items[ri].parentNode.hidden = !ok;
        if (ok) shown++;
      });
      byId('h-count').textContent = shown ? fmt(L.count, {n: shown, t: rounds.length}) : L.none;
    };
    byId('h-text').addEventListener('input', filter);
    byId('h-from').addEventListener('input', filter);
    filter();
    if (rounds.length) choose(0); else panels.append(el('p', 'hint', L.pick));
  } else {
    rounds.forEach(function (r, ri) { renderPanel(ri); });
    rounds.forEach(function (r, ri) {
      if (rounds.length < 2) return;
      var tab = el('button', 'nav');
      tab.type = 'button';
      tab.id = 'tab-' + ri;
      tab.setAttribute('role', 'tab');
      tab.setAttribute('aria-controls', 'panel-' + ri);
      byId('panel-' + ri).setAttribute('aria-labelledby', tab.id);
      tabs.append(tab);
    });
    if (wizard) {
      // The Summary is the sign-off sheet: every answer of every round, and Done under it.
      var sum = el('button', 'nav sum'), all = rounds.reduce(function (n, r) { return n + r.decisions.items.length; }, 0);
      sum.type = 'button';
      sum.id = 'tab-' + rounds.length;
      sum.setAttribute('role', 'tab');
      sum.setAttribute('aria-controls', 'panel-' + rounds.length);
      sum.append(icon(['M7 3h7l4 4v14H7z', 'M14 3v4h4', 'M10 12h5', 'M10 16h5']), el('span', 'nl', L.summary),
        el('span', 'st', fmt(L.answersN, {n: all})));
      tabs.append(sum);
      var sp = el('section');
      sp.id = 'panel-' + rounds.length;
      sp.setAttribute('role', 'tabpanel');
      sp.setAttribute('aria-labelledby', sum.id);
      sp.hidden = true;
      panels.append(sp);
    }
    // The sidebar: the rounds (with more than one), then the open round's items.
    var roundsHead = el('h2', '', L.rounds);
    roundsHead.id = 'side-rounds';
    tabs.className = 'navs';
    tabs.setAttribute('aria-orientation', 'vertical');
    tabs.setAttribute('aria-labelledby', roundsHead.id);
    tabs.hidden = roundsHead.hidden = rounds.length < 2;
    outlineHead.id = 'side-outline';
    outline.setAttribute('aria-labelledby', outlineHead.id);
    sh.nav.append(roundsHead, tabs, outlineHead, outline);
  }
  // The open round's items as a list: a click goes to the item (in Focus, shows it).
  function drawOutline() {
    var cards = active === SUMMARY ? [] : itemCards();
    outline.replaceChildren();
    outlineHead.hidden = outline.hidden = !cards.length;
    cards.forEach(function (card, n) {
      var li = el('li'), b = el('button', 'nav');
      b.type = 'button';
      var item = rounds[active].decisions.items[n];
      b.append(el('span', 'n', String(n + 1)), el('span', 'nl', item.title));
      if (item.blocking) b.append(waitMark('st', L.blockingShort));
      if (item.stakes === 'high') b.append(waitMark('st', L.highShort, '▲'));
      if (item.irreversible) b.append(waitMark('st', L.undoShort, '!'));
      b.addEventListener('click', function () {
        sh.closeSide(false);
        goItem(n);
      });
      li.append(b);
      outline.append(li);
    });
    markOutline();
  }
  function markOutline() {
    Array.prototype.forEach.call(outline.querySelectorAll('button'), function (b, n) {
      if (n === cur[active]) b.setAttribute('aria-current', 'true'); else b.removeAttribute('aria-current');
    });
  }
  function itemCards() {
    var panel = byId('panel-' + active);
    return panel ? Array.prototype.slice.call(panel.querySelectorAll('.item[data-item]')) : [];
  }
  // Focus: one item at a time; the round's free text and its acceptance (or the summary and Done) after the last.
  function place() {
    var panel = byId('panel-' + active), cards = active === SUMMARY ? [] : itemCards(), n = cur[active];
    cards.forEach(function (c, i) { c.classList.toggle('cur', i === n); });
    if (panel) panel.classList.toggle('at-end', n >= cards.length - 1);
    if (panel) panel.classList.toggle('at-start', n <= 0);
    sh.fbar.hidden = !cards.length;
    sh.at.textContent = !cards.length ? '' : fmt(L.itemOf, {i: n + 1, n: cards.length})
      + (rounds.length > 1 ? ' · ' + fmt(L.roundOf, {i: active + 1, n: rounds.length}) : '');
    sh.prev.disabled = n <= 0;
    sh.next.disabled = n >= cards.length - 1;
  }
  function goItem(n) {
    var cards = itemCards();
    if (!cards[n]) return false;
    cur[active] = n;
    place();
    markOutline();
    focusItem(cards[n]);
    if (body.classList.contains('focusing')) cards[n].scrollIntoView({block: 'start'});  // from its question down
    return true;
  }
  function setFocus(on, quiet) {
    body.classList.toggle('focusing', on);
    sh.focusButton.setAttribute('aria-pressed', String(on));
    if (on) sh.closeSide(false);
    place();
    sh.sideState();
    if (quiet) return;
    var card = itemCards()[cur[active]];
    if (card) focusItem(card); else sh.focusButton.focus();
    if (on && card) card.scrollIntoView({block: 'start'});
  }

  // Tabs: the WAI-ARIA tabs pattern with automatic activation.
  var tabButtons = Array.prototype.slice.call(tabs.querySelectorAll('[role=tab]'));
  var SUMMARY = rounds.length;
  // A panel hidden drops its rows; shown, its open boxes draw them again through their toggle.
  function showPanel(p, on) {
    p.hidden = !on;
    p.querySelectorAll(on ? '.attach[open]' : '.att-lines').forEach(function (e) { if (on) e.dispatchEvent(new Event('toggle')); else e.remove(); });
  }
  function showRound(ri) {
    active = ri;
    tabButtons.forEach(function (t, i) {
      showPanel(byId('panel-' + i), i === ri);
      t.setAttribute('aria-selected', i === ri ? 'true' : 'false');
      t.tabIndex = i === ri ? 0 : -1;
    });
    if (!tabButtons.length) showPanel(byId('panel-0'), true);
    place();
    drawOutline();
    acceptShown();
    mainEl.scrollTop = 0;
    if (ri === SUMMARY) {
      showHeader({title: L.summary});  // the sheet says what it is for
      acceptButton.hidden = true;
      renderSummary();
      return;
    }
    var d = rounds[ri].decisions;
    showHeader(d, rounds[ri]);
    acceptButton.hidden = rounds[ri].readonly || !d.items.some(hasRec);
    label(!!undo[ri]);
    fitNotes();  // the single round's summary block was skipped while its panel was hidden
  }
  function acceptShown() {  // the key bar shows the open round's Accept, until it is accepted
    editable.forEach(function (ri) {
      var b = byId('accept-' + ri);
      if (b) b.hidden = accepted[ri] || ri !== active;
    });
  }
  // Which round's state a glyph and a word show; never colour alone.
  function roundState(ri, summary) {
    if (rounds[ri].readonly) return ['✓', L.st_done, 'g-done'];
    if (wizard && accepted[ri]) return ['✓', L.accepted, 'g-acc'];
    if (wizard && changed[ri]) return ['↺', L.stChanged, 'g-chg'];
    return ['●', summary && wizard ? L.notAccepted : L.st_open, 'g-open'];
  }
  function tabName(ri) { return rounds[ri].decisions.tab || rounds[ri].decisions.title; }
  function missingRounds() { return editable.filter(function (ri) { return !accepted[ri] && !closed[ri]; }); }
  var doneButtons = byId('done-block') ? [doneButton, byId('done-block')] : [doneButton];
  // Done waits for every round to be accepted. It stays focusable and says why, instead of a silent grey button.
  function refresh() {
    tabButtons.forEach(function (tab, ri) {
      if (ri === SUMMARY) return;
      var st = roundState(ri), g = el('span', 'gl ' + st[2], st[0]);
      g.setAttribute('aria-hidden', 'true');
      tab.replaceChildren(g, el('span', 'nl', (ri + 1) + ' · ' + tabName(ri)), ' ', el('span', 'st', st[1]));
      var state = byId('accept-state-' + ri);
      if (state) {
        state.textContent = accepted[ri] ? L.acceptedNote : changed[ri] ? L.changedNote : '';
        state.className = 'accept-state' + (changed[ri] && !accepted[ri] ? ' changed' : '');
      }
    });
    acceptShown();
    if (!wizard) return;
    var count = editable.filter(function (ri) { return accepted[ri]; }).length;
    var progress = byId('progress');
    progress.hidden = false;
    progress.textContent = fmt(L.progress, {n: count, t: editable.length});
    var missing = missingRounds(), reason = byId('done-reason');
    var text = !missing.length ? '' : missing.length === 1 ? fmt(L.missingOne, {r: tabName(missing[0])})
      : fmt(L.missingMany, {n: missing.length, r: tabName(missing[0])});
    reason.hidden = !text;
    reason.textContent = text;
    doneButtons.forEach(function (b) { b.setAttribute('aria-disabled', String(!!missing.length)); });
    var summaryReason = byId('summary-reason');
    if (summaryReason) {
      summaryReason.hidden = !text;
      summaryReason.textContent = text;
    }
    if (active === SUMMARY) renderSummary();
  }
  function goToMissing() {
    var missing = missingRounds();
    if (!missing.length) return;
    showRound(missing[0]);
    focusRound(missing[0]);
  }
  byId('done-reason').addEventListener('click', goToMissing);
  function acceptRound(ri) {
    if (!wizard || rounds[ri].readonly || finished || closed[ri]) return;
    accepted[ri] = true;
    changed[ri] = false;
    clearTimeout(timer);
    dirty[ri] = true;
    save();
    refresh();
    // On to the next round not accepted yet, or the summary when there is none.
    var order = editable.filter(function (x) { return x > ri; }).concat(editable.filter(function (x) { return x < ri; }));
    var next = order.filter(function (x) { return !accepted[x]; })[0];
    var to = next === undefined ? SUMMARY : next;
    showRound(to);
    focusRound(to);
  }
  // Focus on the round's tab; with the sidebar hidden (a drawer, Focus) on the round itself, never on the page.
  function focusRound(ri) {
    var tab = tabButtons[ri], panel = byId('panel-' + ri);
    if (tab && tab.offsetParent !== null) return tab.focus();
    panel.tabIndex = -1;
    panel.focus();
  }
  function choiceText(ri, item, priv) {
    var picked = picks(ri, item);
    return {picked: picked, text: picked.map(function (v) {
      if (v === OTHER) return L.other + ': ' + (priv ? L.privateBadge : byId(key(ri, item) + '-t').value || '–');
      if (v === SKIP) return L.skipped;
      return labelOf(item, v);
    }).join(', ') || L.nothing};
  }
  // Every item of the given rounds with its choice, its flags and its comment, under a filter that only hides rows.
  function summaryRows(holder, list, heads) {
    var counts = {all: 0, comment: 0, differs: 0, blocking: 0}, boxes = [];
    var bar = el('div', 'summary-filter'), seg = el('div', 'seg');
    seg.setAttribute('role', 'group');
    seg.setAttribute('aria-label', L.show);
    bar.append(el('span', 'board-label', L.show), seg);
    holder.append(bar);
    list.forEach(function (ri) {
      var r = rounds[ri];
      var box = el('section', 'summary-round');
      if (heads) {
        var st = roundState(ri, true), head = el('h2', '', (ri + 1) + ' · ' + tabName(ri) + ' '), g = el('span', 'gl', st[0]);
        var chip = el('span', 'ss-st ' + st[2]);
        g.setAttribute('aria-hidden', 'true');
        chip.append(g, st[1]);
        head.append(chip);
        box.append(head);
      }
      var ul = el('ul', 'summary-list');
      r.decisions.items.forEach(function (item, n) {
        var priv = isPrivate(ri, item), c = choiceText(ri, item, priv), li = el('li');
        var go = el('button', 'link', (n + 1) + '. ' + item.title);
        go.type = 'button';
        go.addEventListener('click', function () {
          showRound(ri);
          var card = byId('panel-' + ri).querySelectorAll('.item[data-item]')[n];
          focusItem(card);
        });
        li.append(go, el('span', 'summary-choice', c.text));
        var rec = recList(item), flags = [];
        var same = rec.length === c.picked.length && rec.every(function (x) { return c.picked.indexOf(x) >= 0; });
        if (rec.length && !same) flags.push(L.differs);
        if (c.picked.indexOf(OTHER) >= 0) flags.push(L.otherBadge);
        if (c.picked.indexOf(SKIP) >= 0) flags.push(L.skipped);
        var count = item.marks ? marksOf(ri, item).length : 0;
        if (count) flags.push(count === 1 ? L.markBadge : fmt(L.marksBadge, {n: count}));
        var ta = byId(key(ri, item) + '-c'), note = ta ? ta.value.trim() : '';
        if (note) {
          flags.push(L.commentBadge);
          // The Summary is the view most likely to end up in a screenshot: a private comment is only named here.
          li.append(priv ? el('blockquote', 'summary-private', L.privateNote) : el('blockquote', 'summary-note', note));
        }
        noteList(ri, item).forEach(function (x) {
          li.append(el('blockquote', priv ? 'summary-private' : 'summary-note',
            fmt(L.lnNote, {n: x.line, f: item.attachments[x.att].src}) + ': ' + (priv ? L.privateBadge
              : [x.comment, x.instead && L.lnInstead + ': ' + x.instead].filter(Boolean).join('\n'))));
        });
        var marks = el('span', 'flags');  // one cell on the sheet
        flags.forEach(function (f) { marks.append(el('span', 'badge' + (f === L.differs ? ' warn' : ''), f)); });
        if (item.blocking) marks.append(waitMark('badge', L.blocking));  // the agent's mark, not a flag on the answer
        if (priv) marks.append(el('span', 'badge private', L.privateBadge));
        if (marks.firstChild) li.append(marks);
        if (flags.length) li.classList.add('flag');
        li.dataset.show = ['all'].concat(note ? ['comment'] : [], rec.length && !same ? ['differs'] : [],
          item.blocking ? ['blocking'] : []).join(' ');
        li.dataset.show.split(' ').forEach(function (k) { counts[k]++; });
        ul.append(li);
      });
      box.append(ul);
      holder.append(box);
      boxes.push(box);
    });
    var none = el('p', 'hint', L.noneShown);
    holder.append(none);
    Array.prototype.forEach.call(holder.querySelectorAll('.summary-note'), function (q) {
      var more = el('button', 'link note-more', L.more);
      more.type = 'button';
      more.setAttribute('aria-expanded', 'false');
      more.addEventListener('click', function () {
        var open = q.classList.toggle('open');
        more.textContent = open ? L.less : L.more;
        more.setAttribute('aria-expanded', String(open));
      });
      q.after(more);
    });
    function apply() {
      var any = false;
      Array.prototype.forEach.call(seg.children, function (b) { b.setAttribute('aria-pressed', String(b.dataset.show === show)); });
      boxes.forEach(function (box) {
        var shown = 0;
        Array.prototype.forEach.call(box.querySelectorAll('li'), function (li) {
          li.hidden = li.dataset.show.split(' ').indexOf(show) < 0;
          if (!li.hidden) shown++;
        });
        box.hidden = !shown;
        any = any || shown > 0;
      });
      none.hidden = any;
      fitNotes();  // rows shown again were skipped while hidden, maybe at another width
    }
    ['all', 'comment', 'differs', 'blocking'].forEach(function (k) {
      if (k === 'blocking' && !counts.blocking) return;  // a round without the mark looks as it did
      if (k === 'blocking') seg.classList.add('four');  // four labels outgrow a phone, so they wrap as buttons
      var b = el('button', '', L['show_' + k] + '\xa0' + counts[k]);  // a narrow screen wraps the label, never the count
      b.type = 'button';
      b.dataset.show = k;
      b.addEventListener('click', function () { show = k; apply(); });
      seg.append(b);
    });
    apply();
  }
  // CSS cuts a quote at 3 lines; the toggle after it shows only where it does, so measure again when the width changes.
  function fitNotes() {
    Array.prototype.forEach.call(document.querySelectorAll('.summary-note'), function (q) {
      if (q.offsetParent) q.nextSibling.hidden = !q.classList.contains('open') && q.scrollHeight <= q.clientHeight + 1;
    });
  }
  window.addEventListener('resize', fitNotes);
  function drawBlock() {
    var rows = byId('summary-rows');
    if (!rows) return;
    // Rebuild only when an answer changed: a text field's change event on blur would swap the buttons under a click.
    var seen = JSON.stringify(collect(editable[0], false).answers);
    if (seen === blockSeen) return;
    blockSeen = seen;
    rows.replaceChildren();
    summaryRows(rows, editable, false);
  }
  // A second Done below a summary, for the last look before the click.
  function doneCopy() {
    var b = el('button', 'primary', doneButton.textContent);
    b.type = 'button';
    b.addEventListener('click', finish);
    return b;
  }
  function renderSummary() {
    var panel = byId('panel-' + SUMMARY), sheet = el('div', 'ss');
    panel.replaceChildren(sheet);
    sheet.append(el('h2', 'ss-title', L.summary), el('p', 'ss-intro', L.summaryIntro));
    summaryRows(sheet, rounds.map(function (r, ri) { return ri; }), true);
    var end = el('div', 'summary-done'), count = editable.filter(function (ri) { return accepted[ri]; }).length;
    end.append(el('p', 'ss-note', fmt(L.progress, {n: count, t: editable.length}) + ' · ' + L.signNote));
    var why = el('button', 'link reason');
    why.type = 'button';
    why.id = 'summary-reason';
    why.addEventListener('click', goToMissing);
    var done2 = doneCopy();
    done2.setAttribute('aria-describedby', 'summary-reason');
    doneButtons = [doneButton, done2];
    end.append(why, done2);
    sheet.append(end);
    var missing = missingRounds();
    why.hidden = !missing.length;
    why.textContent = byId('done-reason').textContent;
    done2.setAttribute('aria-disabled', String(!!missing.length));
  }
  tabs.addEventListener('click', function (e) {
    var t = e.target.closest('[role=tab]');
    if (t) showRound(tabButtons.indexOf(t));
  });
  tabs.addEventListener('keydown', function (e) {
    var i = tabButtons.indexOf(e.target), n = tabButtons.length, next = null;
    if (i < 0) return;
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') next = (i + 1) % n;
    else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') next = (i - 1 + n) % n;
    else if (e.key === 'Home') next = 0;
    else if (e.key === 'End') next = n - 1;
    if (next === null) return;
    e.preventDefault();
    showRound(next);
    tabButtons[next].focus();
  });

  // "Accept all" sets every item of the open round that has a recommendation to it, comments and marks untouched.
  // A second click restores the choices from before; changing any item's options afterwards ends that undo.
  acceptButton.addEventListener('click', function () {
    var ri = active, items = rounds[ri].decisions.items;
    if (undo[ri]) {
      items.forEach(function (item) {
        if (!undo[ri][item.id]) return;
        setChoice(ri, item, undo[ri][item.id].choice);
        sources[ri][item.id] = undo[ri][item.id].source;
      });
      undo[ri] = null;
    } else {
      undo[ri] = {};
      items.forEach(function (item) {
        undo[ri][item.id] = {source: sources[ri][item.id], choice: picks(ri, item)};
        if (hasRec(item)) {
          setChoice(ri, item, recList(item));
          sources[ri][item.id] = 'accept_all';
        }
      });
    }
    label(!!undo[ri]);
    later(ri, 150);
  });

  // A move of a number item's slider or field: the other follows, Skip goes, and the answer is the user's. A field
  // with no number in it yet ("-", "1e") leaves the slider where it was.
  function moveNumber(t) {
    var ri = Number(t.dataset.round), item = rounds[ri].decisions.items.filter(function (x) { return x.id === t.dataset.num; })[0];
    var k = key(ri, item), range = byId(k + '-n'), field = byId(k + '-v'), skip = byId(k + '-skip');
    if (t === range) field.value = range.value;
    else if (field.value === '') return;
    else range.value = field.value;
    delete range.dataset.unset;
    if (skip) skip.checked = false;
    numShown(ri, item);
    sources[ri][item.id] = 'user';
    if (undo[ri]) {
      undo[ri] = null;
      label(false);
    }
    later(ri, t === range ? 250 : 800);
  }
  document.addEventListener('change', function (e) {
    var t = e.target;
    if (t.dataset.round === undefined) return;
    var ri = Number(t.dataset.round);
    if (t.dataset.num !== undefined && t.type === 'number') t.value = byId(t.id.replace(/-v$/, '-n')).value;  // snapped
    if (t.dataset.item !== undefined && (t.type === 'radio' || t.type === 'checkbox')) {
      if (t.type === 'checkbox' && t.checked) {
        // Skip stands alone: ticking it clears the other boxes, ticking another box clears it.
        document.getElementsByName(t.name).forEach(function (i) {
          if (i !== t && (t.value === SKIP || i.value === SKIP)) i.checked = false;
        });
      }
      if (mirrors[t.name]) mirrors[t.name]();
      var note = t.checked && t.closest('.item') && t.closest('.item').querySelector('.unanswered');
      if (note) note.remove();
      sources[ri][t.dataset.item] = 'user';
      if (undo[ri]) {
        undo[ri] = null;
        label(false);
      }
    }
    later(ri, 250);
  });
  document.addEventListener('input', function (e) {
    var t = e.target;
    if (t.dataset.num !== undefined && t.dataset.round !== undefined) return moveNumber(t);
    if (t.dataset.round === undefined || (t.tagName !== 'TEXTAREA' && t.type !== 'text')) return;
    if (t.classList.contains('other-text')) {
      var pick = byId(t.dataset.pick);
      if (!pick.checked) {
        pick.checked = true;
        pick.dispatchEvent(new Event('change', {bubbles: true}));
      }
    }
    later(Number(t.dataset.round), 800);
  });
  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState === 'hidden' && Object.keys(dirty).length && !finished) save(true);
  });

  // One Done for every editable round: save them all first, so a bad one stops before any round is final.
  function each(list, done) {
    return list.reduce(function (p, ri) {
      return p.then(function (ok) { return !ok ? false : (closed[ri] ? true : send(ri, done)); });
    }, Promise.resolve(true));
  }
  // Done with no answer on an item the agent waits on: the first press goes there and says so, the next closes.
  // An unticked recommendation is an answer ("none of these").
  var warned = '', warnedAt = 0;
  function unwarn() {
    var note = document.querySelector('.unanswered');
    if (note) note.remove();
  }
  function unanswered() {
    var list = [];
    editable.forEach(function (ri) {
      rounds[ri].decisions.items.forEach(function (item, n) {
        if (item.blocking && !closed[ri] && !hasRec(item) && !picks(ri, item).length) list.push([ri, n]);
      });
    });
    return list;
  }
  function finish() {
    if (finished || !editable.length) return;  // a page with nothing to answer (a held round) has no Done to claim
    if (wizard && missingRounds().length) {  // Done is not ready: say why and go there
      status.textContent = byId('done-reason').textContent;
      byId('done-reason').focus();
      return;
    }
    var empty = unanswered(), at = empty[0];
    if (at && warned !== empty.join()) {
      warned = empty.join();
      warnedAt = Date.now();
      if (active !== at[0]) showRound(at[0]);
      // On the item itself, right above its options or their table: no save that goes through clears it there.
      unwarn();
      var note = el('p', 'unanswered');
      note.setAttribute('role', 'alert');
      itemCards()[at[1]].querySelector('.view-bar, .choices').before(note);
      note.textContent = L.empty;
      goItem(at[1]);
      note.scrollIntoView({block: 'center'});  // whatever stands above it in the item
      return;
    }
    if (at && Date.now() - warnedAt < 700) return;  // the rest of a double click is no second look
    doneButtons.forEach(function (b) { b.disabled = true; });
    clearTimeout(timer);
    dirty = {};
    chain = chain.then(function () { return each(editable, false); })
      .then(function (ok) { return ok && each(editable, true); });
    chain.then(function (ok) {
      if (!ok) { doneButtons.forEach(function (b) { b.disabled = false; }); return; }
      finished = true;
      unwarn();
      acceptButton.disabled = true;
      Array.prototype.forEach.call(document.querySelectorAll('main input, main textarea, .mark-tools button, .mark-row button, .n button'), function (i) { i.disabled = true; });
      status.textContent = L.done;
      var banner = byId('banner');
      banner.textContent = data.orphan ? L.doneOrphan : L.doneBanner;
      banner.classList.add('on');
      mainEl.scrollTop = 0;
      // An orphan round's text says what the user must do next: that page stays.
      if (afterDone === 'close' && !data.orphan) leave(banner);
    });
  }
  // The page counts down, then closes itself; in the inbox the list comes back. Cancel keeps it, and so does an open
  // dialog, Keep it open picked in one, or selected text.
  function leave(banner) {
    var line = el('span', '', ' ' + (data.inbox ? L.leavingList : L.leaving)), count = el('span', 'leave-count', '3');
    var cancel = el('button', '', L.cancel), left = 3;
    cancel.type = 'button';
    count.setAttribute('aria-hidden', 'true');  // the banner is an alert: no screen reader says each number
    line.append(count, cancel);
    banner.append(line);
    cancel.focus();
    var tick = setInterval(function () {
      left -= 1;
      count.textContent = String(left);
      if (left > 0) return;
      stop();
      if (afterDone !== 'close' || document.querySelector('dialog[open]') || String(getSelection())) return;
      if (data.inbox) { location.href = '../../'; return; }
      window.close();
      setTimeout(function () { if (!window.closed) banner.append(' ' + L.leaveFailed); }, 300);
    }, 1000);
    function stop() {
      clearInterval(tick);
      line.remove();
    }
    cancel.addEventListener('click', stop);
  }
  doneButton.addEventListener('click', finish);

  // Keyboard shortcuts. They never act while a text field has focus or a modifier key is held, so typing,
  // browser shortcuts and screen reader commands keep working.
  var help = byId('help');
  [[['1–9'], L.kPick], [['j', 'k'], L.kMove], [['↑', '↓'], L.kTabs], [['←', '↑', '→', '↓'], L.kMark],
    [['↑', '↓', 'Home', 'End'], L.kLine], [['Ctrl', 'Enter'], L.kAccept], [['f'], L.kFocus], [shortcut, L.kTheme], [['?'], L.kHelp],
    [['Esc'], L.kLeave]].forEach(function (row) {
    if (historyMode && (row[1] === L.kAccept || row[1] === L.kFocus || row[1] === L.kLine)) return;  // read only, and no Focus
    var dt = el('dt');
    row[0].forEach(function (k, i) {
      if (i) dt.append(' ');
      dt.append(el('kbd', '', k));
    });
    help.querySelector('#help-keys').append(dt, el('dd', '', row[1]));
  });
  function openHelp() { if (!help.open) help.showModal(); }
  sh.keysButton.addEventListener('click', openHelp);
  byId('help-close').addEventListener('click', function () { help.close(); });

  // The reader: a rendered attachment at its full length, wider and in larger type. It opens as it was last left: the
  // inbox keeps its width and size, a run's page only until a reload. Its own copy of the tree, emptied on close so a large file is not held twice.
  var reader = byId('reader'), rdBody = byId('reader-body'), rdOpener = null;
  var RD_SIZES = [14, 15, 17, 19, 22, 26];
  var rdSize = Math.max(0, RD_SIZES.indexOf(Number(prefs.reader_size || 17)));
  var rdWidths = byId('reader-widths'), rdSmaller = byId('reader-smaller'), rdLarger = byId('reader-larger');
  rdWidths.setAttribute('aria-label', L.rdWidth);
  [L.rdNarrow, L.rdWide, L.rdFull].forEach(function (t, i) { rdWidths.children[i].textContent = t; });
  rdSmaller.setAttribute('aria-label', L.rdSmaller);
  rdLarger.setAttribute('aria-label', L.rdLarger);
  byId('reader-close').textContent = L.close;
  var rdToc = byId('reader-toc'), rdKept = {};
  rdToc.firstElementChild.textContent = L.contents;
  function rdWidth(w) {
    reader.dataset.width = w;
    Array.prototype.forEach.call(rdWidths.children, function (b) { b.setAttribute('aria-pressed', String(b.dataset.width === w)); });
  }
  function rdFont(i) {
    rdSize = i;
    reader.style.fontSize = RD_SIZES[i] + 'px';  // a size, never a colour
    rdSmaller.disabled = i === 0;
    rdLarger.disabled = i === RD_SIZES.length - 1;
  }
  function rdLook() { return {reader_width: reader.dataset.width, reader_size: String(RD_SIZES[rdSize])}; }
  // The headings as a list, from three up: a pick scrolls there and takes the focus along.
  function rdContents() {
    var heads = Array.prototype.filter.call(rdBody.querySelectorAll('[role=heading]'),
      function (h) { return h.textContent.trim(); }), list = rdToc.lastElementChild;
    var level = function (h) { return Number(h.getAttribute('aria-level')); }, top = Math.min.apply(null, heads.map(level));
    list.replaceChildren();
    rdToc.open = false;
    rdToc.hidden = heads.length < 3;
    if (rdToc.hidden) return;
    heads.forEach(function (h) {
      var li = el('li'), b = el('button', 'in' + Math.min(2, level(h) - top), h.textContent);
      b.type = 'button';
      b.addEventListener('click', function () {
        rdToc.open = false;
        h.tabIndex = -1;
        h.focus({preventScroll: true});
        // Under the sticky head, whatever its height is now.
        reader.scrollTop += h.getBoundingClientRect().top - rdToc.parentElement.getBoundingClientRect().bottom - 8;
      });
      li.append(b);
      list.append(li);
    });
  }
  function openReader(att, from) {
    rdOpener = from;
    byId('reader-title').textContent = att.caption || att.src;
    rdBody.append(blocks(att.blocks, el('div', 'md reader-md'), 2));  // the reader's title is an h2
    rdWidth(reader.dataset.width || prefs.reader_width || 'wide');
    rdFont(rdSize);
    rdKept = rdLook();
    rdContents();
    reader.showModal();
    reader.scrollTop = 0;
  }
  rdWidths.addEventListener('click', function (e) {
    var b = e.target.closest('button');
    if (b) rdWidth(b.dataset.width);
  });
  // A button that disables itself at the last step would drop the focus onto the dialog: it goes to the other one.
  rdSmaller.addEventListener('click', function () { rdFont(rdSize - 1); if (rdSmaller.disabled) rdLarger.focus(); });
  rdLarger.addEventListener('click', function () { rdFont(rdSize + 1); if (rdLarger.disabled) rdSmaller.focus(); });
  byId('reader-close').addEventListener('click', function () { reader.close(); });
  function rdOutside(e) {  // on the backdrop: the dialog is the target, the point outside its box
    var r = reader.getBoundingClientRect();
    return e.target === reader && (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom);
  }
  // Only a press and a release both outside close it: a selection dragged out of the text ends on the backdrop too.
  var rdDownOut = false;
  reader.addEventListener('pointerdown', function (e) { rdDownOut = rdOutside(e); });
  reader.addEventListener('click', function (e) { if (rdDownOut && rdOutside(e)) reader.close(); });
  reader.addEventListener('close', function () {
    var now = rdLook(), body = {};  // only what changed here: another tab may have kept the other
    Object.keys(now).forEach(function (k) { if (now[k] !== rdKept[k]) body[k] = now[k]; });
    if (prefs.keep && Object.keys(body).length) keepPrefs(body).catch(function () {});  // lost: only a size
    rdBody.replaceChildren();
    if (rdOpener && rdOpener.isConnected) rdOpener.focus();
    rdOpener = null;
  });
  function typing(t) {
    return !!t && (t.isContentEditable || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT'
      || (t.tagName === 'INPUT' && t.type !== 'radio' && t.type !== 'checkbox' && t.type !== 'range'));
  }
  function shown(list) {  // the first enabled input on screen: in the table view the cards' inputs are hidden
    return Array.prototype.filter.call(list, function (i) { return !i.disabled && i.offsetParent !== null; })[0];
  }
  function focusItem(card) {
    var target = shown(card.querySelectorAll('.choices input:checked, .cmp input:checked')) || shown(card.querySelectorAll('input')) || card;
    target.focus();
    card.scrollIntoView({block: 'nearest'});
  }
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && !e.altKey && !historyMode && !typing(e.target) && !help.open
        && !picker.open && !reader.open && !sh.has('side-open')) {
      e.preventDefault();
      if (e.repeat) return;  // held down: one press
      if (!wizard) finish();
      else if (active !== SUMMARY) acceptRound(active);
      else finish();
      return;
    }
    if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || help.open || picker.open || reader.open) return;
    if (e.key === 'Escape') {  // also from a text box: leaving Focus keeps what was typed
      if (sh.has('side-open')) sh.closeSide(true);
      else if (sh.has('focusing')) setFocus(false);
      else return;
      e.preventDefault();
      return;
    }
    if (typing(e.target) || e.target.dataset.line) return;  // a line's number keeps j, k, f, ? and the digits to itself
    if (e.key === '?') {
      e.preventDefault();
      openHelp();
      return;
    }
    if ((e.key === 'f' || e.key === 'F') && !historyMode) {
      e.preventDefault();
      setFocus(!sh.has('focusing'));
      return;
    }
    var panel = byId('panel-' + active);
    if (!panel) return;
    var cards = Array.prototype.slice.call(panel.querySelectorAll('.item[data-item]'));
    var current = e.target.closest ? e.target.closest('.item[data-item]') : null;
    var at = sh.has('focusing') ? cur[active] : cards.indexOf(current);  // in Focus, the item shown
    var k = String(e.key).toLowerCase();  // Caps Lock
    if (k === 'j' || k === 'k') {
      var next = at < 0 ? 0 : at + (k === 'j' ? 1 : -1);
      if (next >= 0 && next < cards.length) {
        e.preventDefault();
        goItem(next);
      }
      return;
    }
    if (/^[1-9]$/.test(e.key) && current && !current.querySelector('.num-pick') && !current.classList.contains('folded')) {
      var input = current.querySelectorAll('.choices input[type=radio], .choices input[type=checkbox]')[Number(e.key) - 1];
      if (!input || input.disabled) return;
      e.preventDefault();
      input.checked = input.type === 'radio' ? true : !input.checked;
      (input.offsetParent === null && byId(input.id.replace(/-o(\d+)$/, '-x$1')) || input).focus();
      input.dispatchEvent(new Event('change', {bubbles: true}));
    }
  });

  if (!historyMode) {
    // #focus=<round>/<item> (from the inbox's start link for a panel row): that round's item in Focus. A hash
    // that names no round and item on this page is ignored.
    var asked = /^#focus=(\d{1,4})\/([A-Za-z0-9][A-Za-z0-9_.-]{0,63})$/.exec(location.hash);
    var askedRound = asked && rounds[Number(asked[1])];
    var askedItem = askedRound && askedRound.decisions ? askedRound.decisions.items.map(function (it) { return it.id; })
      .indexOf(asked[2]) : -1;
    if (askedItem >= 0) {
      active = Number(asked[1]);
      cur[active] = askedItem;  // before showRound, so the sidebar's outline marks it too
    }
    showRound(active);
    refresh();
    if (askedItem >= 0) {
      setFocus(true);
    } else if (window.matchMedia('(max-width: 760px)').matches) {
      // A phone opens in Focus, one item at a time; only at load, so turning the phone never switches it.
      setFocus(true, true);
    }
  }
})();
