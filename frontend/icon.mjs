// Regenerate the offline favicon and desktop window icon from the sidebar mark.
import { readFile, writeFile } from 'node:fs/promises'
import { chromium } from '@playwright/test'

const sizes = [16, 24, 32, 48, 64, 128, 256]
const mark = await readFile(new URL('public/crystal.svg', import.meta.url), 'utf8')
const browser = await chromium.launch()
const images = []
try {
  const page = await browser.newPage()
  for (const size of sizes) {
    const encoded = await page.evaluate(async ({ mark, size }) => {
      const image = new Image()
      const svg = mark.replace('viewBox=', 'width="360" height="400" viewBox=').replace('#191a1e', 'white')
      image.src = 'data:image/svg+xml,' + encodeURIComponent(svg)
      await image.decode()
      const canvas = document.createElement('canvas')
      canvas.width = canvas.height = size
      const context = canvas.getContext('2d')
      context.scale(size / 100, size / 100)
      context.beginPath()
      context.roundRect(1, 1, 98, 98, 22)
      context.fillStyle = '#191a1e'
      context.fill()
      context.lineWidth = 2
      context.strokeStyle = '#ffffff40'
      context.stroke()
      context.imageSmoothingQuality = 'high'
      context.drawImage(image, 19.4, 16, 61.2, 68)
      return canvas.toDataURL('image/png').split(',')[1]
    }, { mark, size })
    images.push(Buffer.from(encoded, 'base64'))
  }
} finally {
  await browser.close()
}

// Each 16-byte ICO directory entry points to a PNG. A zero dimension denotes 256 px.
const directory = Buffer.alloc(6 + 16 * images.length)
directory.writeUInt16LE(1, 2)
directory.writeUInt16LE(images.length, 4)
let offset = directory.length
images.forEach((image, index) => {
  const pos = 6 + 16 * index
  directory[pos] = directory[pos + 1] = sizes[index] % 256
  directory.writeUInt16LE(1, pos + 4)
  directory.writeUInt16LE(32, pos + 6)
  directory.writeUInt32LE(image.length, pos + 8)
  directory.writeUInt32LE(offset, pos + 12)
  offset += image.length
})
await writeFile(new URL('public/crystal.ico', import.meta.url), Buffer.concat([directory, ...images]))
