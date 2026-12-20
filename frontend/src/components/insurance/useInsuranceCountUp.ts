import { useEffect, useRef, useState } from 'react'

function prefersReducedMotion(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return true
  }
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

/**
 * Smoothly animates integer event counts on initial load and patient changes
 * while respecting `prefers-reduced-motion` and avoiding restarts on unrelated renders.
 */
export function useInsuranceCountUp(target: number | null, durationMs = 480): number | null {
  const reduced = prefersReducedMotion()
  const [state, setState] = useState<{ target: number | null; display: number | null }>({
    target: null,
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

    const tick = (now: number) => {
      const progress = Math.min(1, (now - startTs) / durationMs)
      const eased = 1 - Math.pow(1 - progress, 3)
      const current = Math.round(startVal + (goal - startVal) * eased)
      previousRef.current = current
      setState({ target: goal, display: current })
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
  }, [target, durationMs, reduced])

  if (target === null || reduced) {
    return target
  }
  if (state.target === target && state.display !== null) {
    return state.display
  }
  return target
}
