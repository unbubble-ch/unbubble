import { describe, expect, it } from 'vitest'
import { readdirSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { ROW_PROMPTS } from '../../shared/domain/aiPrompts'

/**
 * `/ai` promises every prompt we send a model, each with a name and a sentence
 * saying what it does. The promise is about completeness, so it is checked
 * against the directory rather than against a list written here.
 *
 * `PromptDialog` falls back to the bare file name when a prompt has no entry, so
 * a missing description is invisible in review and merely ugly in production.
 * This is what makes it loud instead.
 *
 * The locale files are read from disk rather than imported. `@nuxtjs/i18n`
 * precompiles locale JSON into vue-i18n message ASTs at import time, so
 * `messages.ai.prompts.item.slug.title` arrives as a node object whose text
 * hides in `.static` -- truthy, never equal to anything, and silently passing
 * every assertion below. Reading the bytes checks the content a translator
 * actually edits.
 */
const ROOT = resolve(import.meta.dirname, '../..')
const PROMPTS_DIR = resolve(ROOT, '../../prompts')

const names = readdirSync(PROMPTS_DIR)
  .filter(file => file.endsWith('.md') && file !== 'README.md')
  .map(file => file.replace(/\.md$/, ''))
  .sort()

interface Item { title?: string, desc?: string }

function promptItems(code: string): Record<string, Item> {
  const raw = readFileSync(resolve(ROOT, `i18n/locales/${code}.json`), 'utf8')
  return JSON.parse(raw).ai?.prompts?.item ?? {}
}

const LOCALES = ['de', 'fr', 'it'].map(code => [code, promptItems(code)] as const)

describe('prompt descriptions', () => {
  it('finds prompts on disk to check against', () => {
    expect(names.length).toBeGreaterThan(0)
  })

  for (const [code, items] of LOCALES) {
    it(`describes every prompt in ${code}`, () => {
      expect(Object.keys(items).sort()).toEqual(names)
      for (const name of names) {
        expect(items[name]?.title, `${code}: ${name} title`).toBeTruthy()
        expect(items[name]?.desc, `${code}: ${name} desc`).toBeTruthy()
      }
    })
  }

  /**
   * The name shown has to describe the prompt rather than repeat its file
   * name. "framing_evidence" would pass the check above while telling a reader
   * exactly as little as the file name it replaced.
   */
  it('never falls back to the file name as a title', () => {
    for (const [code, items] of LOCALES) {
      for (const name of names) {
        const title = items[name]?.title ?? ''
        expect(typeof title, `${code}: ${name}`).toBe('string')
        expect(title, `${code}: ${name}`).not.toBe(name)
        expect(title, `${code}: ${name}`).not.toMatch(/_/)
      }
    }
  })

  /**
   * Since the prompt list and the inventory merged, the table is the only
   * place a prompt is reachable from. A prompt missing from `ROW_PROMPTS`
   * ships as a file nobody can open, which is exactly what the page promises
   * cannot happen.
   */
  it('reaches every prompt from a row of the inventory', () => {
    const reachable = new Set(ROW_PROMPTS.flat())
    expect([...reachable].sort()).toEqual(names)
  })

  it('has one prompt mapping per row of the table', () => {
    for (const [code, items] of LOCALES) {
      const rows = JSON.parse(
        readFileSync(resolve(ROOT, `i18n/locales/${code}.json`), 'utf8')
      ).ai.wo.rows
      expect(rows.length, `${code}: rows vs ROW_PROMPTS`).toBe(ROW_PROMPTS.length)
      expect(Object.keys(items).length).toBe(names.length)
    }
  })
})
