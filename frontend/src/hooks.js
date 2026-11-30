import { useEffect, useState } from 'react'

// Counts down whole seconds from `seconds` (a new value restarts it). Returns the seconds left; 0 when done or when there is nothing to wait for.
export function useCountdown(seconds) {
  const [left, setLeft] = useState(seconds || 0)
  useEffect(() => {
    setLeft(seconds || 0)
    if (!seconds) return undefined
    const timer = setInterval(() => setLeft((value) => (value > 1 ? value - 1 : 0)), 1000)
    return () => clearInterval(timer)
  }, [seconds])
  return left
}
