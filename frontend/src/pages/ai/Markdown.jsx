// AI javobini ko'rsatish: kichik markdown (sarlavha, ro'yxat, jadval, qalin, kod, havola). HTML kiritilmaydi — faqat React elementlari.
import { Link } from 'react-router-dom'

const INLINE = /(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)\s]+\))/g

function inline(text, key = 'i') {
  const out = []
  let last = 0
  let n = 0
  for (const m of text.matchAll(INLINE)) {
    if (m.index > last) out.push(text.slice(last, m.index))
    const tok = m[0]
    const k = `${key}-${n++}`
    if (tok.startsWith('**')) out.push(<strong key={k}>{tok.slice(2, -2)}</strong>)
    else if (tok.startsWith('`')) out.push(<code key={k}>{tok.slice(1, -1)}</code>)
    else {
      const [, label, href] = tok.match(/^\[([^\]]+)\]\(([^)\s]+)\)$/)
      if (href.startsWith('/') && !href.startsWith('//')) out.push(<Link key={k} to={href}>{label}</Link>)
      else if (/^https:\/\//.test(href)) out.push(<a key={k} href={href} target="_blank" rel="noopener noreferrer">{label}</a>)
      else out.push(label)
    }
    last = m.index + tok.length
  }
  if (last < text.length) out.push(text.slice(last))
  return out
}

const cells = (line) => line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim())
const isSep = (line) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(line)
const numeric = (s) => /^[-+]?[\d\s.,]+(\s?(so'm|USD|UZS|\$|%|ta|dona|m2|m²|kg))?$/i.test(s)

export default function Markdown({ text }) {
  const lines = (text || '').replace(/\r/g, '').split('\n')
  const blocks = []
  let i = 0
  while (i < lines.length) {
    const line = lines[i]
    if (!line.trim()) { i++; continue }
    // jadval
    if (line.includes('|') && i + 1 < lines.length && isSep(lines[i + 1])) {
      const head = cells(line)
      const rows = []
      i += 2
      while (i < lines.length && lines[i].includes('|') && lines[i].trim()) rows.push(cells(lines[i++]))
      const k = blocks.length
      // ustun raqamli — hamma to'ldirilgan katagi raqam bo'lsa (sarlavha ham o'ngga)
      const numCol = head.map((_, j) => { const v = rows.map((r) => r[j] || '').filter(Boolean); return v.length > 0 && v.every(numeric) })
      blocks.push(
        <div className="ai-table" key={k}>
          <table className="t">
            <thead><tr>{head.map((h, j) => <th key={j} className={numCol[j] ? 'num' : ''}>{inline(h, `${k}h${j}`)}</th>)}</tr></thead>
            <tbody>{rows.map((r, ri) => <tr key={ri}>{head.map((_, j) => <td key={j} className={numCol[j] ? 'num' : ''}>{inline(r[j] || '', `${k}-${ri}-${j}`)}</td>)}</tr>)}</tbody>
          </table>
        </div>,
      )
      continue
    }
    const h = line.match(/^(#{1,4})\s+(.*)$/)
    if (h) { blocks.push(<div key={blocks.length} className="ai-h">{inline(h[2], `h${i}`)}</div>); i++; continue }
    // ro'yxat
    if (/^\s*([-*•]|\d+[.)])\s+/.test(line)) {
      const ordered = /^\s*\d+[.)]/.test(line)
      const items = []
      while (i < lines.length && /^\s*([-*•]|\d+[.)])\s+/.test(lines[i])) items.push(lines[i++].replace(/^\s*([-*•]|\d+[.)])\s+/, ''))
      const Tag = ordered ? 'ol' : 'ul'
      const k = blocks.length
      blocks.push(<Tag key={k}>{items.map((it, j) => <li key={j}>{inline(it, `${k}l${j}`)}</li>)}</Tag>)
      continue
    }
    // oddiy matn: bo'sh qatorgacha bitta xatboshi
    const para = []
    while (i < lines.length && lines[i].trim() && !/^(#{1,4})\s/.test(lines[i]) && !/^\s*([-*•]|\d+[.)])\s+/.test(lines[i])
      && !(lines[i].includes('|') && i + 1 < lines.length && isSep(lines[i + 1]))) para.push(lines[i++])
    const k = blocks.length
    blocks.push(<p key={k}>{para.map((p, j) => <span key={j}>{j > 0 && <br />}{inline(p, `${k}p${j}`)}</span>)}</p>)
  }
  return <div className="ai-md">{blocks}</div>
}
