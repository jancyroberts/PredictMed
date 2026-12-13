import { useCallback, useEffect, useReducer, useRef, useState } from 'react'

import { toApiClientError, type ApiClientError } from '../services/api'

export interface AsyncState<T> {
  data: T | null
  loading: boolean
  error: ApiClientError | null
  refetch: () => void
}

type AsyncAction<T> =
  | { type: 'start' }
  | { type: 'success'; payload: T }
  | { type: 'error'; error: ApiClientError }

function asyncReducer<T>(
  state: { data: T | null; loading: boolean; error: ApiClientError | null },
  action: AsyncAction<T>,
) {
  switch (action.type) {
    case 'start':
      return { ...state, loading: true, error: null }
    case 'success':
      return { data: action.payload, loading: false, error: null }
    case 'error':
      return { ...state, loading: false, error: action.error }
  }
}

export function useAsyncData<T>(
  loader: (signal: AbortSignal) => Promise<T>,
  deps: readonly unknown[],
): AsyncState<T> {
  const [state, dispatch] = useReducer(asyncReducer<T>, {
    data: null,
    loading: true,
    error: null,
  })
  const [reloadToken, setReloadToken] = useState<number>(0)
  const loaderRef = useRef(loader)

  useEffect(() => {
    loaderRef.current = loader
  })

  const refetch = useCallback(() => {
    setReloadToken((prev) => prev + 1)
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    dispatch({ type: 'start' })

    loaderRef
      .current(controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) {
          dispatch({ type: 'success', payload: result })
        }
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          dispatch({ type: 'error', error: toApiClientError(err) })
        }
      })

    return () => {
      controller.abort()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, reloadToken])

  return { data: state.data, loading: state.loading, error: state.error, refetch }
}
