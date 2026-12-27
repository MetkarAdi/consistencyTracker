const DB = "consistency-offline-v1";
function open() {
  return new Promise((resolve, reject) => {
    const r = indexedDB.open(DB, 1);
    r.onupgradeneeded = () => {
      const db = r.result;
      db.createObjectStore("entities", { keyPath: "key" });
      db.createObjectStore("outbox", { keyPath: "seq", autoIncrement: true });
      db.createObjectStore("meta", { keyPath: "key" });
    };
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => reject(r.error);
  });
}
const req = r => new Promise((resolve, reject) => {
  r.onsuccess = () => resolve(r.result); r.onerror = () => reject(r.error);
});
async function run(names, mode, fn) {
  const db = await open();
  const tx = db.transaction(names, mode);
  const done = new Promise((resolve, reject) => {
    tx.oncomplete = resolve; tx.onerror = () => reject(tx.error); tx.onabort = () => reject(tx.error || Error("Transaction aborted"));
  });
  try { const value = await fn(name => tx.objectStore(name)); await done; return value; }
  catch (e) { try { tx.abort(); } catch {} await done.catch(() => {}); throw e; }
  finally { db.close(); }
}
const key = (user, id) => user + ":" + id;
export async function list(user) {
  return run(["entities"], "readonly", async s => (await req(s("entities").getAll())).filter(e => e.user === Number(user)));
}
export async function queue(user, kind, payload, id = crypto.randomUUID()) {
  user = Number(user);
  return run(["entities","outbox"], "readwrite", async s => {
    const k = key(user,id), old = await req(s("entities").get(k));
    if (old?.conflict) throw Error("Resolve this conflict first");
    const revision = old?.revision || 0;
    const op = { user, operation_id: crypto.randomUUID(), entity_id: id, kind, base_revision: revision, payload };
    await req(s("outbox").add(op));
    await req(s("entities").put({ key: k, user, entity_id: id, kind, revision: revision + 1, payload, pending: true }));
    return id;
  });
}
export async function status(user) {
  return run(["outbox"], "readonly", async s => {
    const ops = (await req(s("outbox").getAll())).filter(o => o.user === Number(user));
    return { pending: ops.length, conflicts: ops.filter(o => o.conflict).length };
  });
}
async function fetchJson(url, body) {
  const r = await fetch("/api/backend/sync" + url, body ? {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body)
  } : { cache: "no-store" });
  if (!r.ok) throw Error("Sync failed (" + r.status + ")");
  return r.json();
}
let running;
export function sync(user, force = false) {
  user = Number(user);
  if (running) return running.catch(() => {}).then(() => sync(user, force));
  running = perform(user, force).finally(() => { running = null; });
  return running;
}
async function perform(user, force) {
  const metaKey = key(user, "sync");
  const meta = await run(["meta"], "readonly", s => req(s("meta").get(metaKey)));
  if (!force && meta?.retryAt > Date.now()) return;
  try {
    const ops = await run(["outbox"], "readonly", async s =>
      (await req(s("outbox").getAll())).filter(o => o.user === user).sort((a,b) => a.seq-b.seq));
    const blocked = new Set();
    for (const op of ops) {
      if (op.conflict) { blocked.add(op.entity_id); continue; }
      if (blocked.has(op.entity_id)) continue;
      const response = await fetchJson("/push", { user_id: user, operations: [{
        operation_id: op.operation_id, entity_id: op.entity_id, kind: op.kind,
        base_revision: op.base_revision, payload: op.payload
      }] });
      const result = response.results[0];
      await run(["entities","outbox"], "readwrite", async s => {
        const k = key(user,op.entity_id), local = await req(s("entities").get(k));
        if (result.status === "applied") {
          await req(s("outbox").delete(op.seq));
          if (local && local.revision <= result.current.revision)
            await req(s("entities").put({ ...local, ...result.current, pending: false, conflict: undefined }));
        } else {
          blocked.add(op.entity_id);
          await req(s("outbox").put({ ...op, conflict: true }));
          if (local) await req(s("entities").put({ ...local, conflict: result.current || { revision: 0 } }));
        }
      });
    }
    let cursor = meta?.cursor || 0, more = true;
    while (more) {
      const page = await fetchJson("/changes?user_id=" + user + "&after=" + cursor);
      await run(["entities","outbox","meta"], "readwrite", async s => {
        const pending = new Set((await req(s("outbox").getAll())).filter(o => o.user === user).map(o => o.entity_id));
        for (const e of page.changes) {
          if (!pending.has(e.entity_id)) await req(s("entities").put({ ...e, key: key(user,e.entity_id), user, pending: false }));
        }
        await req(s("meta").put({ key: metaKey, cursor: page.cursor, failures: 0, retryAt: 0 }));
      });
      cursor = page.cursor; more = page.more;
    }
  } catch (e) {
    await run(["meta"], "readwrite", async s => {
      const old = await req(s("meta").get(metaKey));
      const failures = (old?.failures || 0) + 1;
      await req(s("meta").put({ ...old, key: metaKey, failures, retryAt: Date.now() + Math.min(300000, 1000 * 2**Math.min(failures, 8)) }));
    });
    throw e;
  }
}
export async function resolveConflict(user, id, keepLocal) {
  user = Number(user);
  return run(["entities","outbox"], "readwrite", async s => {
    const k = key(user,id), local = await req(s("entities").get(k));
    if (!local?.conflict) return;
    const current = local.conflict;
    for (const op of await req(s("outbox").getAll()))
      if (op.user === user && op.entity_id === id) await req(s("outbox").delete(op.seq));
    if (keepLocal) {
      const rev = current.revision || 0;
      await req(s("outbox").add({ user, operation_id: crypto.randomUUID(), entity_id: id,
        kind: local.kind, base_revision: rev, payload: local.payload }));
      await req(s("entities").put({ ...local, revision: rev + 1, pending: true, conflict: undefined }));
    } else if (current.revision) {
      await req(s("entities").put({ ...current, key: k, user, pending: false }));
    } else await req(s("entities").delete(k));
  });
}
export async function claimReminder(user, id, day) {
  const k = key(user, "reminder:" + id + ":" + day);
  return run(["meta"], "readwrite", async s => {
    if (await req(s("meta").get(k))) return false;
    await req(s("meta").put({ key: k })); return true;
  });
}
export async function dueReminders(user) {
  const now = new Date(), day = [now.getFullYear(), String(now.getMonth()+1).padStart(2,"0"), String(now.getDate()).padStart(2,"0")].join("-");
  const weekday = (now.getDay()+6)%7;
  return (await list(user)).filter(e => {
    if (e.kind !== "reminder") return false;
    const p = e.payload;
    if (!p.enabled || (p.date ? p.date !== day : !p.weekdays.includes(weekday))) return false;
    const [h,m] = p.at.split(":").map(Number);
    const late = now.getHours()*60 + now.getMinutes() - h*60 - m;
    return late >= 0 && late <= 120;
  }).map(e => ({ ...e, day }));
}

export async function cachedTopics(user, update) {
  const k = key(Number(user), "topics");
  return run(["meta"], update ? "readwrite" : "readonly", async s => {
    if (update) { await req(s("meta").put({ key: k, topics: update })); return update; }
    return (await req(s("meta").get(k)))?.topics || [];
  });
}
