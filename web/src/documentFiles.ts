/** Reading what a person attaches to a question ("내 문서로 묻기", docs/decisions.md D-68).
 * The pure parts: which files are accepted, a .docx's text, and joining the texts of
 * several files under the length the API takes. Nothing here is stored: the text lives
 * in React state until the question is sent. The browser-only readers (PDF, images)
 * are in documentReader.ts. */

/** upload.MAX_FILES and upload.MAX_DOCUMENT_CHARS on the API. */
export const MAX_FILES = 3
export const MAX_CHARS = 30000
/** upload.MAX_IMAGES and upload.MAX_IMAGE_BYTES: pages and photos sent for reading. */
export const MAX_IMAGES = 5
export const MAX_IMAGE_BYTES = 5 * 1024 * 1024

export type FileKind = 'pdf' | 'text' | 'docx' | 'image' | 'hwp' | 'unsupported'

export const HWP_MESSAGE = '한글(HWP) 파일은 읽지 못해요. PDF로 저장해서 올려 주세요.'
export const ACCEPT = '.pdf,.txt,.docx,.jpg,.jpeg,.png,.webp,.hwp,.hwpx'

const IMAGE_TYPES: Record<string, string> = { jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png', webp: 'image/webp' }

function extension(name: string): string {
  const dot = name.lastIndexOf('.')
  return dot < 0 ? '' : name.slice(dot + 1).toLowerCase()
}

export function fileKind(name: string): FileKind {
  const ext = extension(name)
  if (ext === 'pdf') return 'pdf'
  if (ext === 'txt') return 'text'
  if (ext === 'docx') return 'docx'
  if (ext in IMAGE_TYPES) return 'image'
  if (ext === 'hwp' || ext === 'hwpx') return 'hwp'
  return 'unsupported'
}

/** The media type the API takes for an image file name. */
export function imageType(name: string): string | undefined {
  return IMAGE_TYPES[extension(name)]
}

/** Which of the files picked can be added now, and a message for the rest. */
export function acceptFiles(picked: { name: string }[], alreadyAttached: number): { accepted: number[]; message: string } {
  const accepted: number[] = []
  const notes: string[] = []
  picked.forEach((file, index) => {
    const kind = fileKind(file.name)
    if (kind === 'hwp') notes.push(HWP_MESSAGE)
    else if (kind === 'unsupported') notes.push(`${file.name}은(는) 읽을 수 없는 형식이에요. PDF, 사진, 글 파일(.txt, .docx)을 올려 주세요.`)
    else if (alreadyAttached + accepted.length >= MAX_FILES) {
      if (!notes.includes(TOO_MANY)) notes.push(TOO_MANY)
    } else accepted.push(index)
  })
  return { accepted, message: [...new Set(notes)].join(' ') }
}

const TOO_MANY = `한 번에 문서 ${MAX_FILES}개까지 올릴 수 있어요.`

/** The files' texts one after another, each under "[문서 N]" (not the file name, which can
 * hold a name), cut at MAX_CHARS; `truncated` says the end was cut off. */
export function joinTexts(texts: string[]): { text: string; truncated: boolean } {
  const parts = texts.map((text) => text.trim()).filter(Boolean)
  const joined = parts.length === 1 ? parts[0] : parts.map((part, index) => `[문서 ${index + 1}]\n${part}`).join('\n\n')
  return { text: joined.slice(0, MAX_CHARS), truncated: joined.length > MAX_CHARS }
}

/** A PDF page's text items as lines: pdf.js marks the end of a line on an item. */
export function pageText(items: { str?: string; hasEOL?: boolean }[]): string {
  return items.map((item) => (item.str ?? '') + (item.hasEOL ? '\n' : '')).join('').replace(/[ \t]+\n/g, '\n').trim()
}

/** A PDF with (under 20 letters a page) no text layer is a scan: its pages are sent as images. */
export function isScan(pages: string[]): boolean {
  const letters = pages.join('').replace(/\s/g, '').length
  return letters < 20 * Math.max(pages.length, 1)
}

// --- .docx: a zip with word/document.xml -------------------------------------

function readZipEntry(bytes: Uint8Array, wanted: string): { method: number; data: Uint8Array } | null {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)
  // The end-of-directory record sits within the last 64 KiB + 22 bytes.
  let end = -1
  for (let at = bytes.length - 22; at >= Math.max(0, bytes.length - 65557); at--) {
    if (view.getUint32(at, true) === 0x06054b50) {
      end = at
      break
    }
  }
  if (end < 0) return null
  const count = view.getUint16(end + 10, true)
  let at = view.getUint32(end + 16, true)
  const decoder = new TextDecoder()
  for (let index = 0; index < count; index++) {
    if (at + 46 > bytes.length || view.getUint32(at, true) !== 0x02014b50) return null
    const method = view.getUint16(at + 10, true)
    const size = view.getUint32(at + 20, true)
    const nameLength = view.getUint16(at + 28, true)
    const extraLength = view.getUint16(at + 30, true)
    const commentLength = view.getUint16(at + 32, true)
    const local = view.getUint32(at + 42, true)
    const name = decoder.decode(bytes.subarray(at + 46, at + 46 + nameLength))
    if (name === wanted) {
      const start = local + 30 + view.getUint16(local + 26, true) + view.getUint16(local + 28, true)
      return { method, data: bytes.subarray(start, start + size) }
    }
    at += 46 + nameLength + extraLength + commentLength
  }
  return null
}

async function inflate(data: Uint8Array): Promise<Uint8Array> {
  const stream = new Blob([data as BlobPart]).stream().pipeThrough(new DecompressionStream('deflate-raw'))
  return new Uint8Array(await new Response(stream).arrayBuffer())
}

/** Paragraph text of word/document.xml: a line per <w:p>, tabs and breaks kept. */
export function docxXmlText(xml: string): string {
  const lines = xml.split('</w:p>').map((paragraph) => {
    let line = ''
    for (const match of paragraph.matchAll(/<w:t(?:\s[^>]*)?>([^<]*)<\/w:t>|<w:tab\s*\/>|<w:(?:br|cr)\s*\/>/g)) {
      line += match[1] !== undefined ? match[1] : match[0].startsWith('<w:tab') ? '\t' : '\n'
    }
    return line
  })
  return decodeXmlEntities(lines.join('\n')).replace(/\n{3,}/g, '\n\n').trim()
}

function decodeXmlEntities(text: string): string {
  return text
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/&apos;/g, "'")
    .replace(/&#x([0-9a-f]+);/gi, (_, hex: string) => String.fromCodePoint(parseInt(hex, 16)))
    .replace(/&#(\d+);/g, (_, number: string) => String.fromCodePoint(Number(number)))
    .replace(/&amp;/g, '&')
}

/** The text of a .docx file; throws when it has no word/document.xml. */
export async function docxText(bytes: Uint8Array): Promise<string> {
  const entry = readZipEntry(bytes, 'word/document.xml')
  if (!entry) throw new Error('not a docx')
  const raw = entry.method === 0 ? entry.data : entry.method === 8 ? await inflate(entry.data) : null
  if (!raw) throw new Error('unsupported compression')
  return docxXmlText(new TextDecoder().decode(raw))
}
