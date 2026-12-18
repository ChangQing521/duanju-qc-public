export const DEFAULT_SERVICE_URL = 'http://127.0.0.1:8863';

export function readServiceUrl(storage) {
  const savedUrl = storage.getItem('duanju.apiUrl');
  if (!savedUrl) return DEFAULT_SERVICE_URL;

  // Existing plugin installations retain their login address across updates.
  const serviceUrl = savedUrl.replace(
    /^(https?:\/\/(?:127\.0\.0\.1|localhost|\[::1\])):8000(?=\/|$)/i,
    '$1:8863',
  );
  if (serviceUrl !== savedUrl) storage.setItem('duanju.apiUrl', serviceUrl);
  return serviceUrl;
}
