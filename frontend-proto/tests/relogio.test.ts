import { beforeEach, describe, expect, it } from 'vitest'
import { registro } from '@/dev/registro'
import { dataBR, dataCurta, dataNoFuso, diaMes, diasNoPeriodo, esteMes, somarDias, ultimosDias } from '@/lib/relogio'

beforeEach(() => {
  registro.relogio.ativo = true
  registro.relogio.data = '2026-12-16'
  registro.relogio.hora = '12:00'
  registro.relogio.fuso = 'America/Sao_Paulo'
})

describe('datas de calendário (início e fim inclusivos)', () => {
  it('últimos N dias tem exatamente N dias, incluindo hoje', () => {
    expect(ultimosDias(7)).toEqual({ inicio: '2026-12-10', fim: '2026-12-16' })
    expect(diasNoPeriodo(ultimosDias(7))).toBe(7)
    expect(diasNoPeriodo(ultimosDias(30))).toBe(30)
    expect(ultimosDias(1)).toEqual({ inicio: '2026-12-16', fim: '2026-12-16' })
  })
  it('este mês vai do dia 1 até hoje', () => {
    expect(esteMes()).toEqual({ inicio: '2026-12-01', fim: '2026-12-16' })
  })
  it('somar dias atravessa mês, ano e fevereiro bissexto', () => {
    expect(somarDias('2026-12-31', 1)).toBe('2027-01-01')
    expect(somarDias('2028-02-28', 1)).toBe('2028-02-29')
    expect(somarDias('2027-03-01', -1)).toBe('2027-02-28')
  })
  it('no fuso da conta, 23:30 em São Paulo ainda é o dia anterior ao UTC', () => {
    const instante = new Date('2026-12-16T02:30:00Z') // 23:30 do dia 15 em São Paulo (UTC-3)
    expect(dataNoFuso(instante, 'America/Sao_Paulo')).toBe('2026-12-15')
    expect(dataNoFuso(instante, 'UTC')).toBe('2026-12-16')
  })
  it('formata para exibição', () => {
    expect(dataBR('2026-12-09')).toBe('09/12/2026')
    expect(diaMes('2026-12-09')).toBe('09/12')
    expect(dataCurta('2026-12-09')).toBe('09 dez 2026')
    expect(dataCurta(null)).toBe('Sem data')
  })
})
