// Compatibility facade: existing views can keep importing from '../api'.
export { authFetch, errorMessage, http, isAuthenticationError } from './client'
export * from './auth'
export * from './jobs'
export * from './settings'
export * from './scripts'
export * from './media'
export * from './admin'
