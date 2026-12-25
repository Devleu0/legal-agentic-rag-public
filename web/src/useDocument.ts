import { useCallback, useMemo, useRef, useState } from 'react'
import { READ_FAILED, readFile } from './documentReader'
import { acceptFiles, joinTexts, MAX_CHARS } from './documentFiles'

/** The documents attached to the next question (D-68). Kept in React state only: not in
 * the browser's storage and not on the server until the question is sent. */
export interface AttachedFile {
  id: number
  name: string
  status: 'reading' | 'done' | 'error'
  /** What is being read, for the progress line. */
  step: string
  text: string
  note?: string
  error?: string
}

export interface DocumentController {
  files: AttachedFile[]
  /** The text to send: the files' texts, or what the person edited them into. */
  text: string
  setText: (text: string) => void
  reading: boolean
  /** The end of the text was cut at the API's limit. */
  truncated: boolean
  /** Something to tell the person: a file refused, pages left unread. */
  notice: string
  add: (picked: File[]) => void
  remove: (id: number) => void
  clear: () => void
  /** Files that were read and are sent with the question. */
  count: number
}

export function useDocument(): DocumentController {
  const [files, setFiles] = useState<AttachedFile[]>([])
  // The text as the person edited it; null while it is the files' texts as read.
  const [edited, setEdited] = useState<string | null>(null)
  const [notice, setNotice] = useState('')
  const nextId = useRef(1)
  // Files taken off the list while still being read: their result is dropped.
  const live = useRef(new Set<number>())
  const editedRef = useRef<string | null>(null)
  editedRef.current = edited

  const update = useCallback((id: number, change: Partial<AttachedFile>) => {
    setFiles((current) => current.map((file) => (file.id === id ? { ...file, ...change } : file)))
  }, [])

  const add = useCallback(
    (picked: File[]) => {
      const { accepted, message } = acceptFiles(picked, live.current.size)
      setNotice(message)
      for (const index of accepted) {
        const file = picked[index]
        const id = nextId.current++
        live.current.add(id)
        setFiles((current) => [...current, { id, name: file.name, status: 'reading', step: '읽는 중', text: '' }])
        readFile(file, (step) => live.current.has(id) && update(id, { step }))
          .then((read) => {
            if (!live.current.has(id)) return
            update(id, { status: 'done', text: read.text, note: read.note })
            // Text already edited by hand keeps its edits: the new file's text is added at the end.
            if (editedRef.current !== null) setEdited((current) => `${current ?? ''}\n\n${read.text}`.trim().slice(0, MAX_CHARS))
          })
          .catch((error: unknown) => {
            if (!live.current.has(id)) return
            console.warn('Reading a document failed', error)
            update(id, { status: 'error', error: error instanceof Error && error.message ? error.message : READ_FAILED })
          })
      }
    },
    [update],
  )

  const remove = useCallback((id: number) => {
    if (editedRef.current !== null && !window.confirm('고친 내용이 사라져요. 이 문서를 빼고 처음 읽은 내용으로 돌아갈까요?')) return
    live.current.delete(id)
    setFiles((current) => current.filter((file) => file.id !== id))
    setEdited(null)
    setNotice('')
  }, [])

  const clear = useCallback(() => {
    live.current.clear()
    setFiles([])
    setEdited(null)
    setNotice('')
  }, [])

  const joined = useMemo(() => joinTexts(files.filter((file) => file.status === 'done').map((file) => file.text)), [files])
  const text = edited ?? joined.text
  const notes = files.flatMap((file) => (file.note ? [file.note] : []))

  return {
    files,
    text,
    setText: (value) => setEdited(value.slice(0, MAX_CHARS)),
    reading: files.some((file) => file.status === 'reading'),
    truncated: edited === null ? joined.truncated : edited.length >= MAX_CHARS,
    notice: [notice, ...notes].filter(Boolean).join(' '),
    add,
    remove,
    clear,
    count: files.filter((file) => file.status === 'done').length,
  }
}
