import { useEffect, useRef, useState } from 'react'

function prefersReducedMotion(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return true
  }
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

/**
 * Smoothly animates integer or decimal biomarker values from 0 on mount or from
 * the previous value on patient change while respecting `prefers-reduced-motion`
 * and avoiding spurious restarts on unrelated re-renders.
 */
export function useKidneyCountUp(
  target: number | null,
  decimals = 0,
  durationMs = 520,
): number | null {
  const reduced = prefersReducedMotion()
  const [state, setState] = useState<{
    target: number | null
    decimals: number
    display: number | null
  }>({
    target: null,
    decimals,
    display: null,
  })
  const previousRef = useRef<number>(0)

  useEffect(() => {
    if (target === null || reduced || typeof window === 'undefined') {
      previousRef.current = target ?? 0
      return
    }
    const startVal = previousRef.current
    const goal = target
    if (startVal === goal) {
      return
    }

    let rafId = 0
    const startTs = performance.now()
    const factor = Math.pow(10, decimals)

    const tick = (now: number) => {
      const progress = Math.min(1, (now - startTs) / durationMs)
      const eased = 1 - Math.pow(1 - progress, 3)
      const raw = startVal + (goal - startVal) * eased
      const current = decimals === 0 ? Math.round(raw) : Math.round(raw * factor) / factor
      previousRef.current = current
      setState({ target: goal, decimals, display: current })
      if (progress < 1) {
        rafId = window.requestAnimationFrame(tick)
      } else {
        previousRef.current = goal
      }
    }

    rafId = window.requestAnimationFrame(tick)
    return () => {
      if (rafId) {
        window.cancelAnimationFrame(rafId)
      }
    }
  }, [target, decimals, durationMs, reduced])

  if (target === null || reduced) {
    return target
  }
  if (state.target === target && state.decimals === decimals && state.display !== null) {
    return state.display
  }
  return target
}
