import { describe, expect, it } from 'vitest'
import { docxBytes, fileName, textParagraphs, zip } from './docx'

interface ZipEntry {
  name: string
  method: number
  flags: number
  crc: number
  text: string
}

/** The entries of a stored zip, read from its central directory as a zip reader does,
 * each checked against its local header. */
function readZip(bytes: Uint8Array): ZipEntry[] {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)
  const decoder = new TextDecoder()
  const end = bytes.length - 22
  expect(view.getUint32(end, true)).toBe(0x06054b50)
  const count = view.getUint16(end + 10, true)
  const centralSize = view.getUint32(end + 12, true)
  let at = view.getUint32(end + 16, true)
  expect(at + centralSize).toBe(end)
  const entries: ZipEntry[] = []
  for (let index = 0; index < count; index++) {
    expect(view.getUint32(at, true)).toBe(0x02014b50)
    const flags = view.getUint16(at + 8, true)
    const method = view.getUint16(at + 10, true)
    const crc = view.getUint32(at + 16, true)
    const size = view.getUint32(at + 20, true)
    expect(view.getUint32(at + 24, true)).toBe(size)
    const nameLength = view.getUint16(at + 28, true)
    const local = view.getUint32(at + 42, true)
    const name = decoder.decode(bytes.subarray(at + 46, at + 46 + nameLength))

    expect(view.getUint32(local, true)).toBe(0x04034b50)
    expect(view.getUint32(local + 14, true)).toBe(crc)
    expect(view.getUint16(local + 26, true)).toBe(nameLength)
    const start = local + 30 + nameLength + view.getUint16(local + 28, true)
    const data = bytes.subarray(start, start + size)
    entries.push({ name, method, flags, crc, text: decoder.decode(data) })
    expect(crc).toBe(crc32(data))
    at += 46 + nameLength
  }
  return entries
}

/** CRC-32 bit by bit, apart from the table docx.ts uses. */
function crc32(bytes: Uint8Array): number {
  let crc = 0xffffffff
  for (const byte of bytes) {
    crc ^= byte
    for (let bit = 0; bit < 8; bit++) crc = crc & 1 ? (crc >>> 1) ^ 0xedb88320 : crc >>> 1
  }
  return (crc ^ 0xffffffff) >>> 0
}

describe('zip', () => {
  it('writes stored entries with UTF-8 names and the standard CRC-32', () => {
    const bytes = zip([
      ['check.txt', '123456789'],
      ['서식/내용증명.txt', '보증금을 돌려주세요'],
    ])
    expect([...bytes.subarray(0, 4)]).toEqual([0x50, 0x4b, 0x03, 0x04])
    const entries = readZip(bytes)
    expect(entries.map((entry) => entry.name)).toEqual(['check.txt', '서식/내용증명.txt'])
    // The CRC-32 check value for "123456789".
    expect(entries[0].crc).toBe(0xcbf43926)
    expect(entries.every((entry) => entry.method === 0 && entry.flags === 0x0800)).toBe(true)
    expect(entries[1].text).toBe('보증금을 돌려주세요')
  })

  it('writes an empty zip as just the end record', () => {
    expect(zip([])).toHaveLength(22)
    expect(readZip(zip([]))).toEqual([])
  })
})

describe('docxBytes', () => {
  const paragraphs = textParagraphs(
    ['내용증명', '## 보증금 반환 요구', '임대인 **홍길동** 귀하', '  보증금 1억 원을 <2026-12-31>까지 돌려주세요 & 답해 주세요 "꼭"', '줄바꿈\u0007문자'].join('\n'),
    { titleFirst: true },
  )
  const entries = readZip(docxBytes('내용증명 <보증금>', paragraphs))
  const part = (name: string) => entries.find((entry) => entry.name === name)?.text ?? ''

  it('is a zip with the parts Word needs', () => {
    expect(entries.map((entry) => entry.name)).toEqual([
      '[Content_Types].xml',
      '_rels/.rels',
      'word/document.xml',
      'word/_rels/document.xml.rels',
      'word/styles.xml',
      'docProps/core.xml',
    ])
    expect(part('[Content_Types].xml')).toContain(
      '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>',
    )
    expect(part('_rels/.rels')).toContain('Target="word/document.xml"')
    expect(part('word/_rels/document.xml.rels')).toContain('Target="styles.xml"')
    expect(part('word/styles.xml')).toContain('w:eastAsia="맑은 고딕"')
  })

  it('writes the title centered, headings, bold runs and escaped text', () => {
    const document = part('word/document.xml')
    expect(document.startsWith('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document')).toBe(true)
    const body = document.split('<w:body>')[1].split('<w:sectPr>')[0]
    expect(body.match(/<w:p>.*?<\/w:p>/g)).toEqual([
      '<w:p><w:pPr><w:pStyle w:val="Title"/><w:jc w:val="center"/></w:pPr><w:r><w:t xml:space="preserve">내용증명</w:t></w:r></w:p>',
      '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t xml:space="preserve">보증금 반환 요구</w:t></w:r></w:p>',
      '<w:p><w:r><w:t xml:space="preserve">임대인 </w:t></w:r><w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">홍길동</w:t></w:r><w:r><w:t xml:space="preserve"> 귀하</w:t></w:r></w:p>',
      // Leading spaces kept; &, <, > and " escaped.
      '<w:p><w:r><w:t xml:space="preserve">  보증금 1억 원을 &lt;2026-12-31&gt;까지 돌려주세요 &amp; 답해 주세요 &quot;꼭&quot;</w:t></w:r></w:p>',
      // A control character is not allowed in XML and is dropped.
      '<w:p><w:r><w:t xml:space="preserve">줄바꿈문자</w:t></w:r></w:p>',
    ])
    // A4 page.
    expect(document).toContain('<w:pgSz w:w="11906" w:h="16838"/>')
  })

  it('names the document in its properties, escaped', () => {
    expect(part('docProps/core.xml')).toContain('<dc:title>내용증명 &lt;보증금&gt;</dc:title>')
  })
})

describe('textParagraphs', () => {
  it('makes one paragraph per line, with "## " lines as headings', () => {
    expect(textParagraphs('제목\r\n## 1. 사실 관계\r\n본문\r\n')).toEqual([
      { text: '제목' },
      { text: '1. 사실 관계', style: 'heading' },
      { text: '본문' },
      { text: '' },
    ])
  })

  it('makes the first line the title only when asked and when it has text', () => {
    expect(textParagraphs('  임금 체불 진정서  \n본문', { titleFirst: true })[0]).toEqual({ text: '임금 체불 진정서', style: 'title' })
    expect(textParagraphs('\n본문', { titleFirst: true })).toEqual([{ text: '' }, { text: '본문' }])
    // The title wins over a heading mark on the first line.
    expect(textParagraphs('## 진정서', { titleFirst: true })[0]).toEqual({ text: '## 진정서', style: 'title' })
  })
})

describe('fileName', () => {
  it('replaces characters Windows or phones refuse', () => {
    expect(fileName('내용증명: 보증금 반환 요구', 'docx')).toBe('내용증명_보증금_반환_요구.docx')
    expect(fileName('임금 체불 진정서 (2026/11/21)', 'docx')).toBe('임금_체불_진정서_(2026_11_21).docx')
    expect(fileName(' "상담 메모?" ', 'txt')).toBe('상담_메모.txt')
  })

  it('falls back to 문서 when nothing is left', () => {
    expect(fileName(' :?* ', 'docx')).toBe('문서.docx')
    expect(fileName('', 'docx')).toBe('문서.docx')
  })
})
