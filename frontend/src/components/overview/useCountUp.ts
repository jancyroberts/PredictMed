import { useEffect, useState } from 'react'

function prefersReducedMotion(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return true
  }
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

/**
 * Lightweight requestAnimationFrame count-up hook scoped strictly to Overview KPI metrics.
 * Respects `prefers-reduced-motion` and returns null untouched while loading or unavailable.
 */
export function useCountUp(target: number | null, durationMs = 520): number | null {
  const reduced = prefersReducedMotion()
  const [animated, setAnimated] = useState<{ target: number | null; value: number | null }>({
    target: null,
    value: null,
  })

  useEffect(() => {
    if (target === null || reduced || typeof window === 'undefined') {
      return
    }

    let rafId = 0
    const start = performance.now()
    const goal = target

    const tick = (now: number) => {
      const progress = Math.min(1, (now - start) / durationMs)
      // Cubic ease-out for calm executive presentation
      const eased = 1 - Math.pow(1 - progress, 3)
      const current = Math.round(eased * goal)
      setAnimated({ target: goal, value: current })
      if (progress < 1) {
        rafId = window.requestAnimationFrame(tick)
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
  if (animated.target === target && animated.value !== null) {
    return animated.value
  }
  return target === 0 ? 0 : 0
}
