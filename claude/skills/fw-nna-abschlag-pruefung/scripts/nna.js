// Injected into the powercloud "Übersicht NNA/MMMA" tab via javascript_tool.
// Defines window.__nnaLoadIds(belowId?) and window.__nnaFmt(id); state lives in window.__nnaIds / window.__nnaIdx.
// Outputs never contain hrefs/query strings (the browser tool blocks those).

window.__nnaLoadIds = async (belowId) => {
  const g = jQuery('.ui-jqgrid-btable');
  await new Promise(res => { g.one('jqGridLoadComplete', res); g.jqGrid('setGridParam', {rowNum: 1000, page: 1}).trigger('reloadGrid'); setTimeout(res, 20000); });
  const all = [...new Set([...document.querySelectorAll('a[href*="/net:invoice/details/"]')].map(a => a.getAttribute('href').match(/details\/(\d+)/)[1]))];
  window.__nnaIds = belowId ? all.filter(id => +id < +belowId) : all;
  window.__nnaIdx = 0;
  return `Liste: ${all.length}, zu prüfen: ${window.__nnaIds.length}`;
};

window.__nnaFmt = async (id) => {
  const P = s => new DOMParser().parseFromString(s, 'text/html');
  const get = async () => P(await (await fetch('/net:invoice/details/' + id, {credentials: 'include'})).text());
  const links = (doc, re) => [...doc.querySelectorAll('a')].filter(x => re.test(x.getAttribute('href') || ''));

  let doc = await get();
  const m0 = doc.title.match(/NNA:\s*\d+\s*-\s*(.+?)-Details/);
  const rn = m0 ? m0[1].trim() : '?';

  const tbl = [...doc.querySelectorAll('table')].find(t => /Code Liste/.test(t.textContent) && /Ergebnis der Prüfung/.test(t.textContent));
  const rows = tbl ? [...tbl.querySelectorAll('tr')].filter(tr => tr.querySelectorAll('td').length)
    .map(tr => [...tr.querySelectorAll('td')].slice(0, 4).map(td => td.textContent.replace(/\s+/g, ' ').trim()).join(' / ')) : [];
  const codes = rows.map(r => r.split(' / ')[1]);
  if (!tbl || rows.length !== 1 || codes[0] !== 'A26') {
    return `${id} | ${rn} | — → Ignorieren (Ablehnungsgründe: ${tbl ? rows.join(' ; ') : 'Tabelle nicht gefunden'})`;
  }

  const m = tbl.textContent.replace(/\s+/g, ' ').match(/Abschlag von ([\d.]+) ist größer als errechneter Maximalwert von ([\d.]+)/);
  if (!m) return `${id} | ${rn} | — → Ignorieren (kein A26-Text)`;
  const abs = +m[1], max = +m[2], diff = +(abs - max).toFixed(2);
  const pct = max > 0 ? +((abs - max) / max * 100).toFixed(1) : Infinity;
  const head = `${id} | ${rn} | ${abs.toFixed(2)} vs ${max.toFixed(2)} | ${diff.toFixed(2)} € | ${max > 0 ? pct.toFixed(1) : '—'} %`;
  if (max <= 0) return head + ' → Ignorieren (Maximalwert 0)';
  if (pct > window.__nnaMaxPct && diff > window.__nnaMaxEur) return head + ' → Ignorieren';

  const skip = links(doc, /skipSynchronous/)[0];
  if (!skip) return head + ' → FEHLER: kein Überspringen-Link';
  await fetch(new URL(skip.getAttribute('href'), location.origin + '/net:invoice/details/' + id).href, {credentials: 'include'});

  for (let t = 0; t < 2; t++) {
    await new Promise(r => setTimeout(r, t ? 3000 : 1500));
    doc = await get();
    const start = links(doc, /force-execution/)[0];
    if (start) {
      await fetch(new URL(start.getAttribute('href'), location.origin).href, {credentials: 'include'});
      return head + ' → Überspringen + NNA gestartet';
    }
  }
  return links(doc, /skipSynchronous/).length ? head + ' → FEHLER: Start-Link fehlt' : head + ' → Überspringen (direkt Freigegeben)';
};

window.__nnaMaxPct = window.__nnaMaxPct ?? 30;
window.__nnaMaxEur = window.__nnaMaxEur ?? 5;
'NNA-Skript geladen';
