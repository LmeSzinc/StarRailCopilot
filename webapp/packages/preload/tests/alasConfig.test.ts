import {afterEach, expect, test, vi} from 'vitest';
const fs = require('fs');

vi.mock('@common/utils', () => ({getAlasABSPath: () => 'app'}));

afterEach(() => {
  vi.restoreAllMocks();
  vi.resetModules();
});

test.each([
  ['::', '[::1]'],
  ['::1', '[::1]'],
  ['0.0.0.0', '127.0.0.1'],
  ['127.0.0.1', '127.0.0.1'],
])('uses a matching loopback address for WebuiHost %s', async (host, expected) => {
  const {getAlasConfig} = await import('../src/alasConfig');
  vi.spyOn(fs, 'readFileSync').mockReturnValueOnce(
    JSON.stringify({Deploy: {Git: {}, Webui: {WebuiHost: host, WebuiPort: 23456}}}),
  );

  const config = await getAlasConfig();
  expect(config.webuiUrl).toBe(`http://${expected}:23456`);
});
