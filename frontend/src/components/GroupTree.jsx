// Guruhlar daraxti (MoySklad: chapdagi guruhlar) — tovarlar, texkartalar va h.k.
import { useMemo, useState } from 'react'
import { t } from '../i18n'
import Icon, { IconBtn } from './Icon'

// eslint-disable-next-line react-refresh/only-export-components
export function flatTree(groups) {
  const by = {}
  for (const g of groups) (by[g.parent || 0] ||= []).push(g)
  const out = []
  const walk = (pid, depth) => (by[pid] || []).sort((a, b) => a.name.localeCompare(b.name)).forEach((g) => { out.push({ ...g, depth }); walk(g.id, depth + 1) })
  walk(0, 0)
  return out
}

export default function GroupTree({ groups, value, onPick, editable, onEdit, onDelete, rootLabel = 'Tovarlar va xizmatlar', rootIcon = 'products', countKey = 'products_count' }) {
  const tree = useMemo(() => flatTree(groups), [groups])
  const [closed, setClosed] = useState({})
  const hasKids = (id) => groups.some((g) => g.parent === id)
  const hidden = (g) => {
    let p = g.parent
    while (p) {
      if (closed[p]) return true
      p = groups.find((x) => x.id === p)?.parent
    }
    return false
  }
  return (
    <div className="group-tree card">
      <button className={'gt-item' + (!value ? ' active' : '')} onClick={() => onPick('')}>
        <Icon name={rootIcon} size={16} /> {t(rootLabel)}
      </button>
      {tree.filter((g) => !hidden(g)).map((g) => (
        <div key={g.id} className={'gt-row' + (String(value) === String(g.id) ? ' active' : '')} style={{ paddingLeft: 8 + g.depth * 16 }}>
          {hasKids(g.id)
            ? <button className="gt-toggle" onClick={() => setClosed((c) => ({ ...c, [g.id]: !c[g.id] }))}><Icon name={closed[g.id] ? 'chevron-right' : 'chevron-down'} size={14} /></button>
            : <span className="gt-toggle" />}
          <button className="gt-item" onClick={() => onPick(g.id)}>{g.name} <span className="muted small">{g[countKey] || ''}</span></button>
          {editable && <span className="gt-acts"><IconBtn icon="edit" size={14} title="Tahrirlash" onClick={() => onEdit(g)} /><IconBtn icon="delete" size={14} danger title="O'chirish" onClick={() => onDelete(g)} /></span>}
        </div>
      ))}
      <button className={'gt-item muted' + (value === 'none' ? ' active' : '')} onClick={() => onPick('none')}>{t('Guruhsiz')}</button>
    </div>
  )
}

