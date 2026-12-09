// Har bir t('...') / tr('...') matnining ruscha tarjimasi bor — tarjimasiz yangi matn qo'shilsa, test yiqiladi.
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import RU from '../locales/ru.json'

const SRC = join(dirname(fileURLToPath(import.meta.url)), '..')
const files = (dir) => readdirSync(dir).flatMap((f) => {
  const p = join(dir, f)
  if (statSync(p).isDirectory()) return f === '__tests__' ? [] : files(p)
  return /\.jsx?$/.test(f) ? [p] : []
})
const RE = /\b(?:t|tr)\((["'])((?:\\.|(?!\1).)*)\1\s*[,)]/g

describe('ruscha tarjima', () => {
  it("saytdagi barcha matnlar tarjima qilingan", () => {
    const missing = []
    for (const f of files(SRC)) {
      const text = readFileSync(f, 'utf8')
      for (const m of text.matchAll(RE)) {
        const key = m[2].replace(/\\n/g, '\n').replace(/\\(['"\\])/g, '$1')
        if (key && !(key in RU)) missing.push(`${f.slice(SRC.length + 1)}: ${key}`)
      }
    }
    expect(missing).toEqual([])
  })
})
