import { useEffect, useState } from 'react'

export function useAlertsPrefersReducedMotion(): boolean {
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
    const sync = () => setReduced(mq.matches)
    sync()
    if (typeof mq.addEventListener === 'function') {
      mq.addEventListener('change', sync)
      return () => mq.removeEventListener('change', sync)
    }
    mq.addListener(sync)
    return () => mq.removeListener(sync)
  }, [])

  return reduced
}

export function useAlertsCountUp(target: number | null, durationMs = 280): number | null {
  const reduced = useAlertsPrefersReducedMotion()
  const [animState, setAnimState] = useState<{ target: number | null; value: number | null }>({
    target,
    value: target,
  })

  useEffect(() => {
    if (target === null || !Number.isFinite(target) || reduced || durationMs <= 0) {
      return
    }

    const startVal = Math.round(target * 0.6)
    const startTime = performance.now()
    let rafId = 0

    const step = () => {
      const elapsed = Math.max(0, performance.now() - startTime)
      const progress = Math.max(0, Math.min(1, elapsed / durationMs))
      const eased = 1 - Math.pow(1 - progress, 3)
      const current = Math.round(startVal + (target - startVal) * eased)
      setAnimState({ target, value: current })
      if (progress < 1) {
        rafId = requestAnimationFrame(step)
      } else {
        setAnimState({ target, value: target })
      }
    }

    rafId = requestAnimationFrame(step)
    return () => cancelAnimationFrame(rafId)
  }, [target, durationMs, reduced])

  if (target === null || !Number.isFinite(target)) {
    return null
  }
  if (reduced || durationMs <= 0) {
    return target
  }
  return animState.target === target ? animState.value : target
}
