import { create } from 'zustand'
import type { User } from '../lib/api'

type AuthState = {
  user: User | null
  manualLogout: boolean
  setUser: (user: User | null) => void
  clear: (options?: { manual?: boolean }) => void
}

export const useAuth = create<AuthState>((set) => ({
  user: null,
  manualLogout: false,
  setUser: (user) => set({ user, manualLogout: false }),
  clear: (options) => set({ user: null, manualLogout: options?.manual ?? true }),
}))
