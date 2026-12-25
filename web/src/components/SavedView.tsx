import { useState } from 'react'
import { Icon } from '../icons'
import { downloadDocx, textParagraphs, type DocxParagraph } from '../docx'
import { SAVED_KIND } from '../format'
import type { SavedItem } from '../types'


interface Props {
  item: SavedItem
  onChange: (body: string) => boolean
  onDelete: () => boolean
}

/** One thing kept in "보관함": read it again, keep editing a draft, copy, save as a file or delete. */
export function SavedView({ item, onChange, onDelete }: Props) {
  const [text, setText] = useState(item.body)
  const [notice, setNotice] = useState('')
  const [confirming, setConfirming] = useState(false)
  const left = (item.blanks ?? []).filter((blank) => text.includes(blank))
  // Drafts and consultation memos are the person's own to finish, so both can be edited and kept.
  const editable = item.kind === 'document' || item.kind === 'memo'

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text)
      setNotice('복사했어요.')
    } catch {
      setNotice('복사하지 못했어요.')
    }
  }

  // A Word file the person can keep editing in Word, Hangul (한글) or Google Docs.
  const download = () => {
    const paragraphs: DocxParagraph[] =
      item.kind === 'document'
        ? textParagraphs(text, { titleFirst: true })
        : [
            { text: item.title, style: 'title' },
            ...(item.question ? [{ text: `질문: ${item.question}` }, { text: '' }] : []),
            ...textParagraphs(text),
            { text: '' },
            { text: '참고용 안내이며 법률 자문이 아니에요. 법령 원문은 국가법령정보센터에서 확인하세요.' },
          ]
    downloadDocx(item.title, paragraphs)
  }

  return (
    <div className="documents">
      <p className="muted small">
        {SAVED_KIND[item.kind]} · {new Date(item.savedAt).toLocaleString('ko-KR', { dateStyle: 'medium', timeStyle: 'short' })} 저장
      </p>
      <h2 className="documents__title">{item.title}</h2>
      {item.question && <p className="documents__lead">질문: {item.question}</p>}
      <textarea
        className="doc-card__text"
        aria-label={`${item.title} 내용`}
        value={text}
        rows={editable ? 18 : 12}
        readOnly={!editable}
        onChange={(event) => {
          setText(event.target.value)
          setNotice('')
        }}
      />
      {item.kind === 'document' && item.blanks && (
        <p className="small">
          {left.length > 0 ? (
            <>
              채워야 할 칸 {left.length}개: <span className="muted">{left.join(', ')}</span>
            </>
          ) : (
            '빈칸을 모두 채웠어요. 보내기 전에 내용을 한 번 더 확인하세요.'
          )}
        </p>
      )}
      <div className="doc-card__actions">
        {editable && (
          <button
            type="button"
            className="button button--primary"
            disabled={text === item.body}
            onClick={() => setNotice(onChange(text) ? '고친 내용을 저장했어요.' : '이 브라우저에 저장하지 못했어요. 파일로 저장해 두세요.')}
          >
            고친 내용 저장
          </button>
        )}
        <button type="button" className="button" onClick={copy}>
          <Icon name="copy" size={14} /> 복사
        </button>
        <button type="button" className="button" onClick={download} title="Word·한글·구글 문서에서 열고 고칠 수 있는 파일(.docx)로 받아요">
          <Icon name="download" size={14} /> 문서 파일로 받기
        </button>
        {confirming ? (
          <>
            <span className="small">보관함에서 지울까요?</span>
            <button
              type="button"
              className="button"
              onClick={() => {
                if (!onDelete()) {
                  setConfirming(false)
                  setNotice('이 브라우저에서 지우지 못했어요. 잠시 뒤 다시 해 주세요.')
                }
              }}
            >
              지우기
            </button>
            <button type="button" className="link-button" onClick={() => setConfirming(false)}>
              취소
            </button>
          </>
        ) : (
          <button type="button" className="link-button" onClick={() => setConfirming(true)}>
            <Icon name="trash" size={14} /> 보관함에서 지우기
          </button>
        )}
        <span className="answer-actions__notice" role="status">
          {notice}
        </span>
      </div>
      {item.how_to_send && item.how_to_send.length > 0 && (
        <>
          <h5 className="doc-card__sub">보내는 방법</h5>
          <ol className="doc-card__list">
            {item.how_to_send.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ol>
        </>
      )}
      {item.attachments && item.attachments.length > 0 && (
        <>
          <h5 className="doc-card__sub">함께 챙길 것</h5>
          <ul className="doc-card__list">
            {item.attachments.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </>
      )}
      <p className="disclaimer">보관함은 이 브라우저에만 저장돼요. 공용 컴퓨터라면 다 쓴 뒤 지워 주세요.</p>
    </div>
  )
}
