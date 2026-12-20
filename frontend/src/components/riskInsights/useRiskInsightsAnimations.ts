import { useEffect, useState } from 'react'

export function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState<boolean>(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
      return false
    }
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches
  })

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
      return
    }
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)')
    const onChange = () => setReduced(mq.matches)
    onChange()
    if (typeof mq.addEventListener === 'function') {
      mq.addEventListener('change', onChange)
      return () => mq.removeEventListener('change', onChange)
    }
    mq.addListener(onChange)
    return () => mq.removeListener(onChange)
  }, [])

  return reduced
}

export function useRiskCountUp(targetPct: number | null, durationMs = 520): number | null {
  const prefersReduced = usePrefersReducedMotion()
  const [animState, setAnimState] = useState<{ target: number | null; value: number | null }>({
    target: targetPct,
    value: targetPct,
  })

  useEffect(() => {
    if (targetPct === null || !Number.isFinite(targetPct) || prefersReduced || durationMs <= 0) {
      return
    }

    let rafId = 0
    const startTime = performance.now()

    const step = () => {
      const elapsed = Math.max(0, performance.now() - startTime)
      const progress = Math.max(0, Math.min(1, elapsed / durationMs))
      const eased = 1 - Math.pow(1 - progress, 3)
      setAnimState({
        target: targetPct,
        value: Number((targetPct * eased).toFixed(2)),
      })
      if (progress < 1) {
        rafId = requestAnimationFrame(step)
      } else {
        setAnimState({ target: targetPct, value: targetPct })
      }
    }

    rafId = requestAnimationFrame(step)
    return () => cancelAnimationFrame(rafId)
  }, [targetPct, durationMs, prefersReduced])

  if (targetPct === null || !Number.isFinite(targetPct)) {
    return null
  }
  if (prefersReduced || durationMs <= 0) {
    return targetPct
  }
  return animState.target === targetPct ? animState.value : 0
}
