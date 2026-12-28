// Talking to the server. Every change carries the token of the session.

export class Problem extends Error {
  constructor(code, data = {}) {
    super(code);
    this.code = code;
    this.data = data;
  }
}

// Before the login there is no token yet; the server only wants to see the header then.
let token = 'none';
let onLoggedOut = () => {};
export const setToken = (csrf) => { token = csrf ?? 'none'; };
export const whenLoggedOut = (f) => { onLoggedOut = f; };

async function ask(method, path, data, binary = false) {
  const options = { method, headers: {}, cache: 'no-store' };
  if (method !== 'GET') {
    options.headers['X-CSRF-Token'] = token;
    options.headers['Content-Type'] = 'application/json';
    if (method !== 'DELETE') options.body = JSON.stringify(data ?? {});
  }
  let answer, body;
  try {
    answer = await fetch(`/api/${path}`, options);
    if (binary && answer.ok) return await answer.blob();
    body = await answer.json();
  } catch {
    throw new Problem('no_connection');
  }
  if (answer.ok) return body;
  if (body.error === 'login_needed') onLoggedOut();
  throw new Problem(body.error, body);
}

export const scene = (path, images, id) => ask('POST', `${path}/scene`, { include_images: images, recipe_id: id }, true);
export const get = (path) => ask('GET', path);
export const post = (path, data) => ask('POST', path, data);
export const put = (path, data) => ask('PUT', path, data);
export const remove = (path) => ask('DELETE', path);

/** One file. XMLHttpRequest, because fetch does not say how much has been sent. */
function sendFile(path, file, onSent, signal) {
  return new Promise((done, failed) => {
    const request = new XMLHttpRequest();
    request.open('PUT', `/api/${path}`);
    request.setRequestHeader('X-CSRF-Token', token);
    request.setRequestHeader('Content-Type', 'application/octet-stream');
    request.upload.onprogress = (e) => onSent(e.loaded);
    request.onload = () => {
      if (request.status === 200) { onSent(file.size); done(); return; }
      let code = 'cut_short';
      try { code = JSON.parse(request.responseText).error; } catch { /* keep it */ }
      failed(new Problem(code));
    };
    request.onerror = request.onabort = () => failed(new Problem('cut_short'));
    signal.addEventListener('abort', () => request.abort());
    request.send(file);
  });
}

/**
 * Sends the files of a study, a few at a time, numbered: their names stay on this machine.
 * onProgress gets the bytes sent so far.
 */
export async function upload(study, files, onProgress, signal) {
  const sent = new Array(files.length).fill(0);
  let next = 0;
  let total = 0;
  const stop = new AbortController();
  signal.addEventListener('abort', () => stop.abort());
  const lane = async () => {
    while (next < files.length) {
      const n = next++;
      if (stop.signal.aborted) throw new Problem('cut_short');
      await sendFile(`studies/${study}/files/${n}`, files[n], (bytes) => {
        const now = Math.min(bytes, files[n].size);
        total += now - sent[n];
        sent[n] = now;
        onProgress(total);
      }, stop.signal);
    }
  };
  try {
    await Promise.all(Array.from({ length: 4 }, lane));
  } catch (error) {
    stop.abort();
    throw error;
  }
}
