// Bitta valyutaga o'girish (MoySklad kabi balans): bagTo, convertPrice — bugungi kurs bo'yicha.
import { describe, expect, it, vi } from 'vitest'

vi.mock('../api', () => ({ default: { get: () => Promise.resolve({ data: [] }) } }))

const { bagTo, convertPrice, reportCurrency, setReportCurrency } = await import('../currency')

// FALLBACK ro'yxatda kurs yo'q — testda USD kursini rates orqali emas, ro'yxat orqali beramiz
import * as cur from '../currency'
cur.getCurrencies().forEach((c) => { if (c.code === 'USD') c.rate = '12000' })

describe('bagTo', () => {
  it("12 000 so'm va $1 (1$ = 12 000) — 24 000 so'm yoki $2", () => {
    expect(bagTo({ UZS: '12000', USD: '1' }, 'UZS')).toBe(24000)
    expect(bagTo({ UZS: '12000', USD: '1' }, 'USD')).toBe(2)
  })
  it("qarz va avans bir-birini yopadi", () => {
    expect(bagTo({ UZS: '-12000', USD: '1' }, 'UZS')).toBe(0)
  })
  it("bo'sh yoki nol — 0", () => {
    expect(bagTo({}, 'UZS')).toBe(0)
    expect(bagTo({ UZS: '0', USD: '0' }, 'USD')).toBe(0)
  })
  it("kurs yo'q valyuta — null (o'girib bo'lmaydi)", () => {
    expect(bagTo({ EUR: '5' }, 'UZS')).toBeNull()
  })
})

describe('convertPrice', () => {
  it("so'm 2 xona, boshqa valyuta 4 xona", () => {
    expect(convertPrice(1, 'USD', 'UZS')).toBe(12000)
    expect(convertPrice(10000, 'UZS', 'USD')).toBe(0.8333)
  })
})

describe('hisobot valyutasi', () => {
  it("standart — asosiy valyuta, tanlov eslab qolinadi", () => {
    expect(reportCurrency()).toBe('UZS')
    setReportCurrency('USD')
    expect(reportCurrency()).toBe('USD')
    setReportCurrency('XXX') // faol bo'lmagan valyuta — asosiyga qaytadi
    expect(reportCurrency()).toBe('UZS')
  })
})
