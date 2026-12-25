/** The browser-side readers of an attached file (D-68): PDF text with pdf.js, a scan's
 * pages drawn to images, a photo as it is, a .docx or .txt as text. Only what has no
 * text layer goes to the API as images (POST /document/read); text never leaves the
 * browser until the question is sent. pdf.js is loaded when the first PDF is read, so
 * the question screen does not carry it. */

import { readDocumentImages } from './api'
import { docxText, fileKind, imageType, isScan, MAX_IMAGE_BYTES, MAX_IMAGES, pageText } from './documentFiles'
import type { ImagePage } from './types'

type Progress = (step: string) => void

export interface FileRead {
  text: string
  /** A thing the person should know: pages left unread, a cut-off end. */
  note?: string
}

export const READ_FAILED = '이 파일을 읽지 못했어요. 다른 파일로 올리거나, 내용을 직접 붙여 넣어 주세요.'
const NO_TEXT = '글자를 찾지 못했어요. 더 또렷한 사진이나 PDF로 올려 주세요.'
// A scan's page is drawn this wide: wide enough to read small print, small enough to send.
const PAGE_WIDTH = 1600
const MAX_SIDE = 2000

function bytesOf(base64: string): number {
  return Math.floor((base64.length * 3) / 4)
}

function fileBase64(file: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result).split(',')[1] ?? '')
    reader.onerror = () => reject(reader.error)
    reader.readAsDataURL(file)
  })
}

/** A canvas as PNG, or as JPEG when the PNG is over the size the API takes. */
function canvasImage(canvas: HTMLCanvasElement): ImagePage | null {
  const png = canvas.toDataURL('image/png').split(',')[1] ?? ''
  if (bytesOf(png) <= MAX_IMAGE_BYTES) return { media_type: 'image/png', data: png }
  for (const quality of [0.85, 0.7, 0.5]) {
    const jpeg = canvas.toDataURL('image/jpeg', quality).split(',')[1] ?? ''
    if (bytesOf(jpeg) <= MAX_IMAGE_BYTES) return { media_type: 'image/jpeg', data: jpeg }
  }
  return null
}

/** A photo over the API's size, drawn smaller. */
async function shrunk(file: File): Promise<ImagePage | null> {
  const bitmap = await createImageBitmap(file)
  const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height))
  const canvas = document.createElement('canvas')
  canvas.width = Math.round(bitmap.width * scale)
  canvas.height = Math.round(bitmap.height * scale)
  canvas.getContext('2d')?.drawImage(bitmap, 0, 0, canvas.width, canvas.height)
  bitmap.close()
  return canvasImage(canvas)
}

async function readImagePages(images: ImagePage[], progress: Progress): Promise<string> {
  progress('사진에서 글자를 읽는 중')
  const { text } = await readDocumentImages(images)
  return text
}

async function readPdf(file: File, progress: Progress): Promise<FileRead> {
  const pdfjs = await import('pdfjs-dist')
  pdfjs.GlobalWorkerOptions.workerSrc = (await import('pdfjs-dist/build/pdf.worker.min.mjs?url')).default
  const pdf = await pdfjs.getDocument({ data: new Uint8Array(await file.arrayBuffer()) }).promise
  try {
    const pages: string[] = []
    for (let number = 1; number <= pdf.numPages; number++) {
      progress(`PDF ${pdf.numPages}쪽 중 ${number}쪽 읽는 중`)
      const content = await (await pdf.getPage(number)).getTextContent()
      pages.push(pageText(content.items as { str?: string; hasEOL?: boolean }[]))
    }
    if (!isScan(pages)) return { text: pages.join('\n\n') }
    // No text layer: draw the first pages and have them read on the API.
    const count = Math.min(pdf.numPages, MAX_IMAGES)
    const images: ImagePage[] = []
    for (let number = 1; number <= count; number++) {
      progress(`스캔한 PDF ${count}쪽 중 ${number}쪽 그리는 중`)
      const page = await pdf.getPage(number)
      const viewport = page.getViewport({ scale: PAGE_WIDTH / page.getViewport({ scale: 1 }).width })
      const canvas = document.createElement('canvas')
      canvas.width = Math.round(viewport.width)
      canvas.height = Math.round(viewport.height)
      await page.render({ canvas, viewport }).promise
      const image = canvasImage(canvas)
      if (image) images.push(image)
      canvas.width = canvas.height = 0
    }
    if (images.length === 0) throw new Error('no page image')
    const text = await readImagePages(images, progress)
    return { text, note: pdf.numPages > count ? `스캔한 PDF는 앞 ${count}쪽만 읽어요.` : undefined }
  } finally {
    void pdf.destroy()
  }
}

/** The text of one attached file. Throws (a message for the screen) when it cannot be read. */
export async function readFile(file: File, progress: Progress): Promise<FileRead> {
  const kind = fileKind(file.name)
  let read: FileRead
  if (kind === 'text') {
    read = { text: await file.text() }
  } else if (kind === 'docx') {
    read = { text: await docxText(new Uint8Array(await file.arrayBuffer())) }
  } else if (kind === 'pdf') {
    read = await readPdf(file, progress)
  } else if (kind === 'image') {
    const type = imageType(file.name) as ImagePage['media_type']
    const image = file.size <= MAX_IMAGE_BYTES ? { media_type: type, data: await fileBase64(file) } : await shrunk(file)
    if (!image) throw new Error('이 사진은 너무 커서 읽지 못해요. 크기를 줄여 다시 올려 주세요.')
    read = { text: await readImagePages([image], progress) }
  } else {
    throw new Error(READ_FAILED)
  }
  if (!read.text.trim()) throw new Error(NO_TEXT)
  return read
}
