/** "2027-06-10 시행 예정": the only text on hand is a version not yet in force. */
export function ScheduledTag({ date }: { date: string }) {
  return (
    <span className="scheduled-tag" title="아직 효력이 없는 개정 조문이에요. 지금 적용되는 내용과 다를 수 있어요.">
      {date} 시행 예정
    </span>
  )
}
