export type BadgeTone = 'pending' | 'approved' | 'rejected' | 'neutral'

const toneClasses: Record<BadgeTone, string> = {
  pending: 'bg-amber-50 text-amber-800 border-amber-200',
  approved: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  rejected: 'bg-red-50 text-red-800 border-red-200',
  neutral: 'bg-slate-100 text-slate-700 border-slate-200',
}

const dotClasses: Record<BadgeTone, string> = {
  pending: 'bg-amber-500',
  approved: 'bg-emerald-500',
  rejected: 'bg-red-500',
  neutral: 'bg-slate-400',
}

export function StatusBadge({ label, tone }: { label: string; tone: BadgeTone }) {
  return (
    <span
      className={
        'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold whitespace-nowrap ' +
        toneClasses[tone]
      }
    >
      <span className={'size-1.5 rounded-full ' + dotClasses[tone]} aria-hidden="true" />
      {label}
    </span>
  )
}
