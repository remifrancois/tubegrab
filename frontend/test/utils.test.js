import test from 'node:test'
import assert from 'node:assert/strict'
import { cleanUrl, formatBytes, formatDuration } from '../src/utils.js'

test('cleanUrl removes tracking and time parameters', () => {
  assert.equal(
    cleanUrl('https://www.youtube.com/watch?v=VWsmc6IHSRI&t=84s&pp=tracking'),
    'https://www.youtube.com/watch?v=VWsmc6IHSRI',
  )
})

test('cleanUrl handles short, shorts, live and embed links', () => {
  for (const url of [
    'https://youtu.be/VWsmc6IHSRI?si=abc',
    'https://www.youtube.com/shorts/VWsmc6IHSRI?feature=share',
    'https://www.youtube.com/live/VWsmc6IHSRI?t=10',
    'https://www.youtube.com/embed/VWsmc6IHSRI',
  ]) {
    assert.equal(cleanUrl(url), 'https://www.youtube.com/watch?v=VWsmc6IHSRI')
  }
})

test('cleanUrl leaves other websites and invalid YouTube IDs unchanged', () => {
  assert.equal(cleanUrl('https://example.com/watch?v=VWsmc6IHSRI'), 'https://example.com/watch?v=VWsmc6IHSRI')
  assert.equal(cleanUrl('https://www.youtube.com/watch?v=short'), 'https://www.youtube.com/watch?v=short')
})

test('formatBytes scales with binary units', () => {
  assert.equal(formatBytes(0), '0 B')
  assert.equal(formatBytes(1536), '1.5 KB')
  assert.equal(formatBytes(3 * 1024 ** 3), '3.0 GB')
})

test('formatDuration formats minutes and hours', () => {
  assert.equal(formatDuration(65), '1:05')
  assert.equal(formatDuration(3661), '1:01:01')
  assert.equal(formatDuration(0), '')
})