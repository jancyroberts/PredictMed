interface SkeletonBlockProps {
  rows?: number
}

export function SkeletonBlock({ rows = 3 }: SkeletonBlockProps) {
  return (
    <div className="animate-pulse space-y-3 p-5" aria-busy="true" aria-label="Loading section">
      {Array.from({ length: rows }, (_, idx) => (
        <div key={idx} className="flex items-center justify-between gap-4">
          <div className="h-4 w-2/5 rounded bg-slate-200" />
          <div className="h-4 w-1/4 rounded bg-slate-100" />
        </div>
      ))}
    </div>
  )
}
