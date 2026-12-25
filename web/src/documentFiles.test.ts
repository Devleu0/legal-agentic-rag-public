import { describe, expect, it } from 'vitest'
import { zip } from './docx'
import { acceptFiles, docxText, docxXmlText, fileKind, HWP_MESSAGE, isScan, joinTexts, MAX_CHARS, MAX_FILES, pageText } from './documentFiles'

const XML = '<w:document><w:body><w:p><w:r><w:t>제1조 (보증금)</w:t></w:r></w:p><w:p><w:r><w:t xml:space="preserve">금 </w:t></w:r><w:r><w:t>5,000만원 &amp; 월세</w:t></w:r><w:r><w:tab/><w:t>끝</w:t></w:r></w:p></w:body></w:document>'

describe('fileKind', () => {
  it('sorts files by extension, any case', () => {
    expect(['a.PDF', 'b.txt', 'c.docx', 'd.JPG', 'e.jpeg', 'f.png', 'g.webp', 'h.hwp', 'i.hwpx', 'j.xlsx', 'noext'].map(fileKind)).toEqual([
      'pdf', 'text', 'docx', 'image', 'image', 'image', 'image', 'hwp', 'hwp', 'unsupported', 'unsupported',
    ])
  })
})

describe('acceptFiles', () => {
  it('takes up to three files in all and says why it left the rest', () => {
    const picked = [{ name: '1.pdf' }, { name: '2.png' }, { name: '3.txt' }, { name: '4.pdf' }]
    expect(acceptFiles(picked, 0)).toMatchObject({ accepted: [0, 1, 2], message: `한 번에 문서 ${MAX_FILES}개까지 올릴 수 있어요.` })
    expect(acceptFiles(picked.slice(0, 2), 2).accepted).toEqual([0])
  })

  it('refuses HWP with a hint to save it as PDF, and unknown formats by name', () => {
    expect(acceptFiles([{ name: '계약서.hwp' }], 0)).toEqual({ accepted: [], message: HWP_MESSAGE })
    const other = acceptFiles([{ name: '표.xlsx' }, { name: '메모.txt' }], 0)
    expect(other.accepted).toEqual([1])
    expect(other.message).toContain('표.xlsx')
  })
})

describe('joinTexts', () => {
  it('numbers several documents, not by file name', () => {
    expect(joinTexts(['  가  ', '', '나'])).toEqual({ text: '[문서 1]\n가\n\n[문서 2]\n나', truncated: false })
    expect(joinTexts(['하나'])).toEqual({ text: '하나', truncated: false })
  })

  it('cuts at the API limit and says so', () => {
    const joined = joinTexts(['가'.repeat(MAX_CHARS - 5), '나'.repeat(100)])
    expect(joined.text).toHaveLength(MAX_CHARS)
    expect(joined.truncated).toBe(true)
  })
})

describe('PDF text', () => {
  it('breaks lines where pdf.js says a line ends', () => {
    expect(pageText([{ str: '해고' }, { str: '통지서', hasEOL: true }, { str: '귀하', hasEOL: true }])).toBe('해고통지서\n귀하')
  })

  it('treats a PDF with almost no text as a scan', () => {
    expect(isScan(['', '  ', ''])).toBe(true)
    expect(isScan(['가'.repeat(300)])).toBe(false)
    expect(isScan([])).toBe(true)
  })
})

describe('.docx', () => {
  it('reads paragraphs, runs, tabs and entities', () => {
    expect(docxXmlText(XML)).toBe('제1조 (보증금)\n금 5,000만원 & 월세\t끝')
  })

  it('reads word/document.xml from a stored zip', async () => {
    const bytes = zip([['[Content_Types].xml', '<x/>'], ['word/document.xml', XML]])
    expect(await docxText(bytes)).toContain('5,000만원 & 월세')
  })

  it('reads a deflated entry', async () => {
    const data = new Uint8Array(await new Response(new Blob([XML]).stream().pipeThrough(new CompressionStream('deflate-raw'))).arrayBuffer())
    const name = new TextEncoder().encode('word/document.xml')
    const local = new DataView(new ArrayBuffer(30))
    local.setUint32(0, 0x04034b50, true)
    local.setUint16(8, 8, true)
    local.setUint32(18, data.length, true)
    local.setUint16(26, name.length, true)
    const central = new DataView(new ArrayBuffer(46))
    central.setUint32(0, 0x02014b50, true)
    central.setUint16(10, 8, true)
    central.setUint32(20, data.length, true)
    central.setUint16(28, name.length, true)
    central.setUint32(42, 0, true)
    const end = new DataView(new ArrayBuffer(22))
    end.setUint32(0, 0x06054b50, true)
    end.setUint16(10, 1, true)
    end.setUint32(12, 46 + name.length, true)
    end.setUint32(16, 30 + name.length + data.length, true)
    const parts = [new Uint8Array(local.buffer), name, data, new Uint8Array(central.buffer), name, new Uint8Array(end.buffer)]
    const bytes = new Uint8Array(parts.reduce((sum, part) => sum + part.length, 0))
    let at = 0
    for (const part of parts) {
      bytes.set(part, at)
      at += part.length
    }
    expect(await docxText(bytes)).toContain('제1조 (보증금)')
  })

  it('refuses a zip without a document', async () => {
    await expect(docxText(zip([['other.xml', '<x/>']]))).rejects.toThrow()
    await expect(docxText(new Uint8Array(40))).rejects.toThrow()
  })
})
