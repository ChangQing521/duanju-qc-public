export const AUTH_REQUIRED_CODE = 'QC_AUTH_REQUIRED';
const AUTH_REQUIRED_MESSAGE = '登录已过期，请重新连接本地服务。';

export function isAuthenticationError(error) {
  // Electron invoke preserves the message, but can discard custom error fields.
  const message = String(error?.message || '');
  return error?.status === 401 || error?.response?.status === 401
    || error?.code === AUTH_REQUIRED_CODE
    || message.includes('[' + AUTH_REQUIRED_CODE + ']')
    || /登录已过期|会话已失效|未登录/.test(message);
}

function authenticationError() {
  const error = new Error(AUTH_REQUIRED_MESSAGE);
  error.status = 401;
  error.code = AUTH_REQUIRED_CODE;
  return error;
}

export function createServiceApi({ service, getBridge, fetchImpl = globalThis.fetch, onSessionExpired }) {
  return async (path, options = {}) => {
    const loginRequest = path.split('?')[0] === '/api/auth/login';
    const requestedToken = service.token;
    if (!loginRequest && !requestedToken) throw authenticationError();
    const request = { url: service.url, token: requestedToken, path, method: options.method || 'GET', body: options.body };
    try {
      const bridge = getBridge?.();
      if (bridge?.api) return await bridge.api(request);
      const response = await fetchImpl(service.url + path, {
        method: request.method,
        headers: { 'Content-Type': 'application/json', ...(requestedToken ? { Authorization: 'Bearer ' + requestedToken } : {}) },
        body: options.body === undefined ? undefined : JSON.stringify(options.body),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        const error = new Error(data.detail || '请求失败：' + response.status);
        error.status = response.status;
        throw error;
      }
      return data;
    } catch (error) {
      if (!loginRequest && isAuthenticationError(error)) {
        // A late response from an old token must not log out a new session.
        if (requestedToken && service.token === requestedToken) onSessionExpired?.();
        throw authenticationError();
      }
      throw error;
    }
  };
}
