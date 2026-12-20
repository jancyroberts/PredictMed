import { type ReactNode, useEffect, useRef, useState } from 'react'

import { usePrefersReducedMotion } from './useRiskInsightsAnimations'

interface RevealSectionProps {
  children: ReactNode
  className?: string
}

export function RevealSection({ children, className = '' }: RevealSectionProps) {
  const ref = useRef<HTMLDivElement | null>(null)
  const prefersReduced = usePrefersReducedMotion()
  const [intersected, setIntersected] = useState<boolean>(false)

  useEffect(() => {
    if (prefersReduced || typeof IntersectionObserver === 'undefined') {
      return
    }
    const el = ref.current
    if (!el) {
      return
    }

    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setIntersected(true)
          observer.disconnect()
        }
      },
      { threshold: 0.01, rootMargin: '160px 0px' },
    )
    observer.observe(el)

    // Ensure elements already near viewport or below dynamic mount always reveal smoothly
    const rafId = requestAnimationFrame(() => {
      const rect = el.getBoundingClientRect()
      if (rect.top <= (window.innerHeight || 900) + 160) {
        setIntersected(true)
        observer.disconnect()
      }
    })
    const fallbackTimer = window.setTimeout(() => {
      setIntersected(true)
      observer.disconnect()
    }, 550)

    return () => {
      cancelAnimationFrame(rafId)
      window.clearTimeout(fallbackTimer)
      observer.disconnect()
    }
  }, [prefersReduced])

  const visible =
    prefersReduced || typeof IntersectionObserver === 'undefined' || intersected

  return (
    <div
      ref={ref}
      className={`pm-cri-reveal ${visible ? 'pm-cri-reveal-visible' : ''} ${className}`.trim()}
    >
      {children}
    </div>
  )
}
