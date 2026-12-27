// Markdown as a formatted document. Everything is escaped first, then marked up. `word` turns the names inside a text into links.
import { h } from '/common.js';

const slot = (keep, html) => { keep.push(html); return `\u0001${keep.length - 1}\u0001`; };
export function inline(text, word = h, inside) {
  const keep = inside || [];   // a part inside of a part keeps its pieces in the same list
  let s = (inside ? text : String(text).replace(/[\u0001]/g, ''))
    .replace(/`([^`\n]+)`/g, (_, c) => slot(keep, `<code>${word(c)}</code>`))
    .replace(/!?\[([^\]\n]*)\]\(([^)\s]+)[^)]*\)/g, (_, t, u) => slot(keep, /^https?:/.test(u) ? `<a href="${h(u)}" target="_blank" rel="noopener noreferrer">${h(t || u)}</a>` : word(u.split('#')[0], t)))
    .replace(/\*\*([^*\n]+)\*\*|__(?!\w+__)([^_\n]+)__/g, (_, a, b) => slot(keep, `<strong>${inline(a ?? b, word, keep)}</strong>`))
    .replace(/(^|[\s(])[*_](?=\S)([^*_\n]+)(?<=\S)[*_](?=[\s).,;:!?]|$)/g, (_, p, a) => p + slot(keep, `<em>${inline(a, word, keep)}</em>`));
  s = word(s); if (inside) return s; for (let i = 0; i < 9 && s.includes('\u0001'); i++) s = s.replace(/\u0001(\d+)\u0001/g, (_, k) => keep[k]);
  return s;
}
// The few HTML tags that a README uses for its looks. Each line stays one line, because `start` counts them. What stands in backticks is text about a tag and stays.
const TAGS = /<\/?(?:div|center|span|picture|source|sub|sup|details|summary|h[1-6]|strong|em|img|kbd|table|tr|td|th|tbody|thead)(?:\s[^<>]*)?\/?>|(?:<\/|(?<!\w)<)[pbia](?:\s[^<>]*)?>/gi;   // Vec<i> is code and no tag
const looks = l => l.replace(/\[!\[([^\]]*)\]\([^)]*\)\]\(([^)]*)\)/g, '[$1]($2)').split(/(`[^`]*`)/).map((x, i) => i % 2 || !x.includes('<') ? x : x.replace(/<img\s[^<>]*?\balt="([^"]*)"[^<>]*>/gi, (_, a) => a && `Picture: ${a.replace(/&quot;/g, '"').replace(/&amp;/g, '&')}`).replace(/<a\s[^<>]*?\bhref="([^"\s]+)"[^<>]*>([^<>]*)<\/a>/gi, '[$2]($1)').replace(/<(strong|b)>([^<>]*)<\/\1>/gi, '**$2**').replace(/^\s*<h([1-6])(?:\s[^<>]*)?>(.*)<\/h\1>\s*$/i, (_, n, t) => '#'.repeat(+n) + ' ' + t).replace(TAGS, '')).join('');
// `start` is the line at which the reader should begin. The block that holds it gets the mark "here". `file`: only in a file are HTML tags there for its looks. In what a person or an agent said they are words, and stay.
export function markdown(text, word = h, start = 0, file = false) {
  let fence = ''; const lines = text.replace(/\r/g, '').split('\n').map(l => { const m = l.trim().match(/^(```+|~~~+)/); if (m && (!fence || l.trim().startsWith(fence))) { fence = fence ? '' : m[1]; return l; } return fence || !file ? l : looks(l); }), out = []; let i = 0;
  const put = (from, html) => { const here = start && from <= start && start < i; out.push(here ? html.replace(/^<(\w+)/, '<$1 data-here') : html); };
  const list = depth => {
    const m0 = lines[i].match(/^(\s*)([-*+]|\d+[.)])\s+/), num = /\d/.test(m0[2]), items = [], nums = [];
    while (i < lines.length) {
      const m = lines[i].match(/^(\s*)([-*+]|\d+[.)])\s+(.*)$/);
      if (m && (m[1].length < m0[1].length || m[1].length <= m0[1].length + 1 && /\d/.test(m[2]) !== num)) break;   // bullets between two numbers are a list of their own
      if (m && m[1].length > m0[1].length + 1 && items.length && depth < 5) { items[items.length - 1] += list(depth + 1); continue; }
      if (m) { const t = m[3].match(/^\[([ xX])\]\s+(.*)$/); items.push(t ? `<span class="fact">${t[1] === ' ' ? 'open' : 'done'}</span> ${inline(t[2], word)}` : inline(m[3], word)); nums.push(parseInt(m[2])); i++; continue; }
      if (/^\s{2,}\S/.test(lines[i]) && items.length) { items[items.length - 1] += ' ' + inline(lines[i].trim(), word); i++; continue; }
      if (!lines[i].trim() && /^\s*([-*+]|\d+[.)])\s+/.test(lines[i + 1] || '')) { i++; continue; }
      break;
    }
    return `<${num ? `ol start="${parseInt(m0[2])}"` : 'ul'}>${items.map((x, k) => `<li${num && k && nums[k] > nums[k - 1] + 1 ? ` value="${nums[k]}"` : ''}>${x}</li>`).join('')}</${num ? 'ol' : 'ul'}>`;
  };
  while (i < lines.length) {
    const from = i, l = lines[i]; let m;
    if (!l.trim()) { i++; continue; }
    if ((m = l.match(/^\s*(```+|~~~+)\s*(\S*)/))) { const b = []; i++; while (i < lines.length && !lines[i].trim().startsWith(m[1])) b.push(lines[i++]); i++; put(from, `<pre>${h(b.join('\n'))}</pre>`); continue; }
    if ((m = l.match(/^(#{1,6})\s+(.*?)#*\s*$/))) { i++; put(from, `<h${m[1].length + 1}>${inline(m[2], word)}</h${m[1].length + 1}>`); continue; }
    if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(l)) { i++; put(from, '<hr>'); continue; }
    if (l.includes('|') && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1] || '')) {
      const row = r => r.trim().replace(/^\||\|$/g, '').split(/(?<!\\)\|/).map(c => inline(c.trim().replace(/\\\|/g, '|'), word)), head = row(l), rows = []; i += 2;
      while (i < lines.length && lines[i].includes('|') && lines[i].trim()) rows.push(row(lines[i++]));
      put(from, `<div class="wide"><table><thead><tr>${head.map(c => `<th>${c}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`); continue;
    }
    if (/^\s*>/.test(l)) { const b = []; while (i < lines.length && /^\s*>/.test(lines[i])) b.push(lines[i++].replace(/^\s*>\s?/, '')); put(from, `<blockquote>${markdown(b.join('\n'), word, 0, file)}</blockquote>`); continue; }
    if (/^\s*([-*+]|\d+[.)])\s+/.test(l)) { const html = list(0); put(from, html); continue; }
    const b = []; while (i < lines.length && lines[i].trim() && !/^(#{1,6}\s|\s*(```|~~~|>)|\s*([-*+]|\d+[.)])\s+)/.test(lines[i])) b.push(lines[i++]);
    if (!b.length) b.push(lines[i++]);
    put(from, `<p>${inline(file ? b.join('\n').replace(/<br\s*\/?>/g, '\n') : b.join('\n'), word)}</p>`);
  }
  return out.join('\n');
}
