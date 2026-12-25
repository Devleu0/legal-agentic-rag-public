import { useRef } from 'react'
import { ACCEPT, MAX_CHARS, MAX_FILES } from '../documentFiles'
import { Icon } from '../icons'
import type { DocumentController } from '../useDocument'

/** Shown with the attach button and under the attached files (D-68). */
export const PRIVACY_NOTE = '올린 문서는 서버나 이 브라우저에 저장하지 않아요. 주민번호·전화번호·계좌번호는 가려서 보내요.'

/** The paperclip: picks up to three files (PDF, photo, .txt, .docx). */
export function AttachButton({ document, disabled }: { document: DocumentController; disabled: boolean }) {
  const input = useRef<HTMLInputElement>(null)
  const full = document.files.length >= MAX_FILES
  return (
    <>
      <input
        ref={input}
        type="file"
        className="sr-only"
        accept={ACCEPT}
        multiple
        tabIndex={-1}
        aria-hidden="true"
        onChange={(event) => {
          document.add([...(event.target.files ?? [])])
          // The same file can be picked again after it was removed.
          event.target.value = ''
        }}
      />
      <button
        type="button"
        className="icon-button composer__attach"
        disabled={disabled || full}
        onClick={() => input.current?.click()}
        aria-label="내 문서 올리기"
        title={full ? `문서는 ${MAX_FILES}개까지 올릴 수 있어요` : `내 문서 올리기 (PDF·사진·글 파일 ${MAX_FILES}개까지)\n${PRIVACY_NOTE}`}
      >
        <Icon name="paperclip" />
      </button>
    </>
  )
}

/** The attached files as chips with their progress, and the text read from them to
 * look over and fix before asking: a scan's misread words, a name to delete. */
export function AttachPanel({ document }: { document: DocumentController }) {
  if (document.files.length === 0 && !document.notice) return null
  const ready = document.files.some((file) => file.status === 'done')
  return (
    <div className="attach">
      {document.files.length > 0 && (
        <ul className="attach__files">
          {document.files.map((file) => (
            <li key={file.id} className={`attach__chip attach__chip--${file.status}`}>
              <Icon name={file.status === 'reading' ? 'loader' : file.status === 'error' ? 'alert' : 'file'} size={14} className={file.status === 'reading' ? 'spin' : undefined} />
              <span className="attach__name">{file.name}</span>
              <span className="attach__state" role="status">
                {file.status === 'reading' ? file.step : file.status === 'error' ? file.error : ''}
              </span>
              <button type="button" className="attach__remove" onClick={() => document.remove(file.id)} aria-label={`${file.name} 빼기`} title="빼기">
                <Icon name="x" size={14} />
              </button>
            </li>
          ))}
        </ul>
      )}
      {document.notice && <p className="attach__notice">{document.notice}</p>}
      {ready && (
        <div className="attach__text">
          <label htmlFor="attach-text">문서에서 읽은 글. 틀린 글자나 지우고 싶은 개인정보를 고친 뒤 질문하세요.</label>
          <textarea id="attach-text" rows={6} value={document.text} maxLength={MAX_CHARS} onChange={(event) => document.setText(event.target.value)} />
          {document.truncated && <p className="attach__notice">글이 길어서 {MAX_CHARS.toLocaleString('ko-KR')}자까지만 보내요.</p>}
        </div>
      )}
      <p className="attach__privacy">{PRIVACY_NOTE}</p>
    </div>
  )
}
