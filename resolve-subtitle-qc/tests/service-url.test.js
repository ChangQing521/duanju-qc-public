const assert = require('node:assert/strict');
const test = require('node:test');

function storedService(url) {
  const values = new Map([['duanju.token', 'existing-session']]);
  if (url !== undefined) values.set('duanju.apiUrl', url);
  return {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
  };
}

test('new plugin connections use the new backend port', async () => {
  const { readServiceUrl } = await import('../design/src/service-url.mjs');
  assert.equal(readServiceUrl(storedService()), 'http://127.0.0.1:8863');
});

test('saved loopback connections move to 8863 without clearing the session', async () => {
  const { readServiceUrl } = await import('../design/src/service-url.mjs');
  for (const [saved, expected] of [
    ['http://127.0.0.1:8000', 'http://127.0.0.1:8863'],
    ['http://localhost:8000/', 'http://localhost:8863/'],
    ['https://[::1]:8000/service', 'https://[::1]:8863/service'],
  ]) {
    const storage = storedService(saved);
    assert.equal(readServiceUrl(storage), expected);
    assert.equal(storage.getItem('duanju.apiUrl'), expected);
    assert.equal(storage.getItem('duanju.token'), 'existing-session');
    assert.equal(readServiceUrl(storage), expected);
  }
});

test('custom remote addresses and other ports keep their saved configuration', async () => {
  const { readServiceUrl } = await import('../design/src/service-url.mjs');
  for (const saved of [
    'http://127.0.0.1:8863',
    'http://127.0.0.1:9000',
    'http://192.168.1.20:8000',
    'https://qc.example.com:8000',
    'http://localhost:80000',
  ]) {
    const storage = storedService(saved);
    assert.equal(readServiceUrl(storage), saved);
    assert.equal(storage.getItem('duanju.apiUrl'), saved);
  }
});
