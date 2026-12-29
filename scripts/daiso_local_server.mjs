/**
 * GitHub Actions 수집용 로컬 daiso-mcp HTTP 브리지 (127.0.0.1:18787)
 * 운영 종료된 원격 mcp.aka.page 대신 로컬 빌드된 daiso-mcp Worker 엔트리포인트를 인프로세스로 구동합니다.
 */
import http from 'node:http';
import fs from 'node:fs';
import { pathToFileURL } from 'node:url';

const PORT = Number(process.env.LOCAL_MCP_PORT || 18787);
const DIST_INDEX = process.env.DAISO_DIST_INDEX || '/tmp/daiso-mcp/dist/index.js';

if (!globalThis.caches) {
  const mem = new Map();
  globalThis.caches = {
    default: {
      async match(req) {
        const key = typeof req === 'string' ? req : req?.url;
        const hit = key ? mem.get(key) : undefined;
        return hit ? hit.clone() : undefined;
      },
      async put(req, resp) {
        const key = typeof req === 'string' ? req : req?.url;
        if (key && resp) mem.set(key, resp.clone());
      }
    }
  };
}

async function start() {
  if (!fs.existsSync(DIST_INDEX)) {
    console.error(`[daiso_local_server] ${DIST_INDEX} 파일이 없어 CLI 폴백 모드로 동작합니다.`);
    return;
  }

  const mod = await import(pathToFileURL(DIST_INDEX).href);
  const worker =
    typeof mod?.default?.fetch === 'function'
      ? mod.default
      : typeof mod?.app?.fetch === 'function'
      ? mod.app
      : null;

  if (!worker) {
    console.error('[daiso_local_server] Worker fetch 핸들러를 찾지 못해 CLI 폴백 모드로 동작합니다.');
    return;
  }

  const ctx = {
    waitUntil(p) {
      Promise.resolve(p).catch(() => {});
    },
    passThroughOnException() {}
  };

  const server = http.createServer(async (req, res) => {
    try {
      const url = `http://127.0.0.1:${PORT}${req.url || '/'}`;
      const headers = new Headers();
      for (const [k, v] of Object.entries(req.headers)) {
        if (Array.isArray(v)) headers.set(k, v.join(', '));
        else if (typeof v === 'string') headers.set(k, v);
      }
      const webReq = new Request(url, { method: req.method || 'GET', headers });
      const webResp = await worker.fetch(webReq, {}, ctx);
      const outHeaders = {};
      webResp.headers.forEach((val, key) => {
        outHeaders[key] = val;
      });
      res.writeHead(webResp.status, outHeaders);
      const buf = Buffer.from(await webResp.arrayBuffer());
      res.end(buf);
    } catch (err) {
      res.writeHead(500, { 'Content-Type': 'application/json; charset=utf-8' });
      res.end(JSON.stringify({ success: false, error: { message: String(err?.message || err) } }));
    }
  });

  server.listen(PORT, '127.0.0.1', () => {
    console.log(`[daiso_local_server] Listening on http://127.0.0.1:${PORT}`);
  });
}

start().catch((err) => {
  console.error('[daiso_local_server] 시작 실패:', err);
});
