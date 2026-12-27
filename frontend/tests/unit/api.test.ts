import { describe, expect, it } from 'vitest'
import { keyFrom } from '@/lib/api'

describe('a product key made from its name', () => {
  it.each([
    ['Basic tee', 'basic-tee'],
    ['Camisa básica', 'camisa-basica'],
    ['  Polo / long sleeve  ', 'polo-long-sleeve'],
    ['---', ''],
  ])('%s gives %s', (name, key) => {
    expect(keyFrom(name)).toBe(key)
  })

  it('never passes the format\'s 64 characters', () => {
    expect(keyFrom('a'.repeat(100))).toHaveLength(64)
  })
})
